from secrets import token_urlsafe

from sqlalchemy import select
from sqlmodel import Session, col

from api.device_auth import hash_key
from database import engine
from models.models import Sensor


def get_number(all_devices: list[int], devices_without_keys: list[int]) -> int:
    chosen = input('Which device do you want a key for?')
    if not chosen.isnumeric():
        print('Must be a number')
        return get_number(all_devices, devices_without_keys)
    chosen = int(chosen)
    if chosen not in all_devices:
        print('Device does not exist')
        return get_number(all_devices, devices_without_keys)
    if chosen not in devices_without_keys:
        can_continue = ""
        while can_continue not in ['y', 'Y', 'n', 'N']:
            can_continue = input('Device already has a key, do you want to continue? Y/N')
        if can_continue in ['y', 'Y']:
            return int(chosen)
        else:
            return -1
    return chosen


def get_keys_for_devices():
    with Session(engine) as db:
        devices = db.scalars(select(Sensor)).all()

        print("Sensors | (* = missing key)")
        all_devices = []
        devices_without_keys = []
        for dev in devices:
            all_devices.append(dev.id)
            key_ind = ''
            if dev.api_key_hash is None:
                devices_without_keys.append(dev.id)
                key_ind = '*'
            print(f"{dev.id} | {dev.name} | {key_ind}")

        chosen = get_number(all_devices, devices_without_keys)
        if chosen == -1:
            return
        token = token_urlsafe(48)
        this_device = db.scalars(select(Sensor).where(col(Sensor.id) == chosen)).one()
        this_device.api_key_hash = hash_key(token)
        db.commit()
        print(f'Sensor id {chosen}, name {this_device.name} updated with hash {token}')


if __name__ == "__main__":
    get_keys_for_devices()
