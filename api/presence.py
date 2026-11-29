import os
import secrets
from datetime import datetime, timedelta

import requests

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy.testing.plugin.plugin_base import logging
from sqlmodel import Session

from api.device_auth import hash_key
from models.models import Device, DeviceLog
from api.auth import get_db
from sqlalchemy import select

presence_ingest_router = APIRouter(
    prefix="/api/presence"
)

basic = HTTPBasic()
HOME_REGION = "Home"
LOG_INTERVAL = timedelta(minutes=5)
NTFY_TOPIC = os.environ.get("NTFY_TOPIC")
logger = logging.getLogger("uvicorn.error")


def presence_device_auth(creds: HTTPBasicCredentials = Depends(basic), db: Session = Depends(get_db)) -> Device:
    device = db.scalar(select(Device).where(Device.device_name == creds.username))

    if device is None or not secrets.compare_digest(device.key_hash, hash_key(creds.password)):
        raise HTTPException(status_code=401, detail="Invalid key", headers={"WWW-Authenticate": "Basic"})

    return device


def send_notification(is_home: bool):
    if not NTFY_TOPIC:
        return

    message_string = "Entered Home" if is_home else "Left Home"

    try:
        response = requests.post(
            "https://ntfy.sh/" + NTFY_TOPIC, data=message_string, timeout=5)
        response.raise_for_status()
    except requests.RequestException as e:
        logger.warning("ntfy failed: %s", type(e).__name__)


@presence_ingest_router.post("")
def receive_presence_info(message: dict, background_tasks: BackgroundTasks,
                          device: Device = Depends(presence_device_auth),
                          db: Session = Depends(get_db)):
    kind = message.get("_type")
    event_type = ""

    # regular updates list the regions the phone is in, which corrects any missed transition
    if kind == "location":
        home = HOME_REGION in (message.get("inregions") or [])
        event_type = "Location log home " + str(home)
    # owntracks has detected a change in region
    elif kind == "transition" and message.get("desc") == HOME_REGION and message.get("event") in ("enter", "leave"):
        home = message["event"] == "enter"  # are we entering or leaving
        event_type = message["event"]

    # other kind of event
    else:
        return []

    now = datetime.utcnow()
    device.last_seen = now
    changed = home != device.is_home
    if changed:
        device.is_home, device.last_change = home, now

    # get last time we updated
    last_logged = db.scalar(
        select(DeviceLog.timestamp)
        .where(DeviceLog.device_name == device.device_name)
        .order_by(DeviceLog.timestamp.desc())
        .limit(1)
    )
    # always log real movement, only rate limit repeated location updates
    # so either, owntracks says we've changed region, or a regular location update flags as a different location
    # We also may have no logs, or haven't logged anything since the interval
    # in all these cases, allow a log
    if (kind == "transition" or changed or last_logged is None
            or now - last_logged >= LOG_INTERVAL):
        db.add(DeviceLog(device_name=device.device_name, timestamp=now, event=event_type))

    if changed:
        background_tasks.add_task(send_notification, home)
    db.commit()
    return []
