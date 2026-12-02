import logging
from datetime import timedelta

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


CAMERA_TYPE = "camera"


def poll_camera_temps():
    try:
        cams = blink_client.get_cameras()
    except Exception as e:
        logger.warning("Get cameras failed: %s", type(e).__name__)
        return

    # get_cameras() is {name: attributes}; we only need the attributes.
    # Skip cameras that never report a temperature (e.g. the doorbell).
    cams = [c for c in cams.values() if c.get("temperature_c") is not None]

    with SessionLocal() as db:
        sensors = get_or_create_camera_sensors(db, cams)
        for cam in cams:
            db.add(SensorReading(
                temp=cam["temperature_c"],
                humidity=0.0,  # cameras have no humidity sensor
                sensor_id=sensors[str(cam["camera_id"])].id,
            ))
        db.commit()


def get_or_create_camera_sensors(db, cams) -> dict[str, Sensor]:
    """Return {camera_id: Sensor}, adding a Sensor row for any camera we haven't seen."""
    sensors = {
        s.vendor_sensor_id: s
        for s in db.scalars(select(Sensor).where(Sensor.sensor_type == CAMERA_TYPE))
    }
    for cam in cams:
        camera_id = str(cam["camera_id"])
        if camera_id not in sensors:
            sensor = Sensor(
                name=cam["name"],
                temp_calibration=0.0,
                humidity_calibration=0.0,
                sensor_type=CAMERA_TYPE,
                vendor_sensor_id=camera_id,
            )
            db.add(sensor)
            sensors[camera_id] = sensor
    db.flush()  # assigns ids to the new rows so readings can reference them
    return sensors
