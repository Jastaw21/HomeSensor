from secrets import token_urlsafe
from sqlalchemy import select
from sqlmodel import Session, col

from api.device_auth import hash_key
from database import engine
from models.models import Device

if __name__ == "__main__":

    name = input("Device name").strip()
    # basic auth splits username:password on the first colon
    if not name or ":" in name:
        raise SystemExit("name must not be empty or contain ':'")

    token = token_urlsafe(32)
    with Session(engine) as db:
        device = db.scalar(select(Device).where(col(Device.device_name) == name))

        if device is None:
            device = Device(device_name=name, key_hash=hash_key(token))
            db.add(device)
        elif input("exists, rotate? y/N").lower() == "y":
            device.key_hash = hash_key(token)
        else:
            raise SystemExit("Unchanged")

        db.commit()
    print(f"Password: {token}")
