import hashlib

from fastapi import Depends, HTTPException, Header
from sqlalchemy import select
from sqlmodel import Session, col

from api.auth import get_db
from models.models import Sensor


def hash_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def get_current_device(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Sensor:
    scheme, _, token = (authorization or "").partition(" ")

    # check we're using bearer auth and have a token
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Missing device key")

    # have a token, now check it
    sensor = db.scalar(select(Sensor).where(col(Sensor.api_key_hash) == hash_key(token)))
    # token isn't valid
    if sensor is None:
        raise HTTPException(status_code=401, detail="Invalid device key")

    return sensor
