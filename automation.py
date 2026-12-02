import hashlib
import logging
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select

import blink_client
import threading
from database import SessionLocal
from models.models import Automation, Device, utc_now, Sensor, SensorReading

ARM_DELAY = timedelta(minutes=2)
RETRY_DELAY = timedelta(minutes=5)
logger = logging.getLogger("uvicorn.error")
_update_lock = threading.Lock()


def desired_state(devices, now):
    # we have someone home, we don't want it armed
    if any(d.is_home for d in devices):
        return False

    # one or more devices are in an unknown state, don't do anything
    if not devices or any(d.is_home is None or d.last_change is None for d in devices):
        return None  # none return means do nothing

    # we're out of the delay window
    if now - max(d.last_change for d in devices) >= ARM_DELAY:
        return True

    # still in window, do nothing
    return None


def update():
    with _update_lock, SessionLocal() as db:
        auto = db.get(Automation, 1)

        if auto is None or not auto.enabled:
            return

        now = utc_now()
        want = desired_state(db.scalars(select(Device)).all(), now)

        # either theres no automation, or we're already in the right state
        if want is None or want == auto.last_desired:
            return

        # are we still within the retry ban window
        if auto.last_error and auto.last_attempt_at and now - auto.last_attempt_at < RETRY_DELAY:
            return

        # we're now trying
        auto.last_attempt_at = now
        try:
            blink_client.set_armed(want)
            auto.last_desired, auto.last_applied_at, auto.last_error = want, utc_now(), None
        except Exception as e:
            # it may have gone through anyway (e.g. timeout), so forget what we think Blink is set to
            auto.last_desired = None
            auto.last_error = f"{type(e).__name__}: {e}"[:200]
            logger.warning("blink failed: %s", type(e).__name__)
        db.commit()


def poll_camera_temps():
    try:
        cams: dict = blink_client.get_cameras()
    except Exception as e:
        logger.warning("Get cameras failed: %s", type(e).__name__)
        return

    insert_new_cameras_if_required(cams)
    with SessionLocal() as db:
        for cam in cams:
            this_cam = db.scalar(select(Sensor).where(Sensor.vendor_sensor_id == cam.get("camera_id")))
            if this_cam is None:
                logger.warning("Couldn't find camera")
                continue
            temp_c = cam.get("temperature_c")
            if temp_c is None:
                continue
            humidity = 0.0
            reading = SensorReading(
                temp=temp_c, humidity=humidity, sensor_id=this_cam.sensor_id
            )
            db.add(reading)
        db.commit()


def insert_new_cameras_if_required(cameras_in: dict):
    with SessionLocal() as db:
        existing_cameras = db.scalars(select(Sensor).where(Sensor.sensor_type == "camera")).all()
        existing_ids = [i.camera_id for i in existing_cameras]
        for k, v in cameras_in.items():
            camera_id = v["camera_id"]
            if camera_id not in existing_ids:
                new_cam = Sensor(
                    name=v["name"],
                    temp_calibration=0.0,
                    humidity_calibration=0.0,
                    sensor_type="Camera",
                    vendor_sensor_id=camera_id
                )
                db.add(new_cam)
            db.commit()
