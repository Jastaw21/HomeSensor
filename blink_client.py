import asyncio
import getpass
import json
import os
import sys
import threading
import time

import aiohttp
from blinkpy import api
from blinkpy.auth import Auth, LoginError, BlinkTwoFARequiredError
from blinkpy.blinkpy import Blink

CREDS_FILE = os.environ.get("BLINK_CREDS")
NETWORK_ID = os.environ.get("BLINK_NETWORK_ID")
REFRESH_MARGIN = 5 * 60
CALL_TIMEOUT = 90

_lock = threading.Lock()


class BlinkError(Exception):
    pass


def save_creds(auth: Auth):
    if CREDS_FILE is None:
        raise BlinkError("BLINK_CREDS not set")

    data = {k: v for k, v in auth.login_attributes.items() if k != "password"}
    tmp = CREDS_FILE + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f)
    os.replace(tmp, CREDS_FILE)


async def connect(session) -> Blink:
    if CREDS_FILE is None:
        raise BlinkError("BLINK_CREDS not set")
    with open(CREDS_FILE) as f:
        auth = Auth(json.load(f), no_prompt=True, session=session)

    if not auth.token or (auth.expiration_date or 0) - time.time() < REFRESH_MARGIN:
        tokens = await api.oauth_refresh_token(auth, auth.refresh_token, auth.hardware_id)
        if not tokens:
            raise LoginError("Refresh failed, run new login")
        tokens.setdefault("refresh_token", auth.refresh_token)
        await auth._process_token_data(tokens)
        save_creds(auth)

    blink = Blink(session=session)
    blink.auth = auth
    blink.setup_urls()
    return blink


async def read_armed(blink):
    status = await api.request_network_status(blink, NETWORK_ID)

    try:
        return bool(status["network"]["armed"])
    except (KeyError, TypeError):
        raise BlinkError("Could not read network state") from None


def _run(coro_fn, *args):
    if not CREDS_FILE or not NETWORK_ID:
        raise BlinkError("BLINK_CREDS or BLINK_NETWORK_ID not set")

    with _lock:
        return asyncio.run(asyncio.wait_for(coro_fn(*args), CALL_TIMEOUT))


async def load_cameras(blink: Blink) -> Blink:
    try:
        ok = await blink.setup_post_verify()
    except Exception as e:
        raise BlinkError("couldnt load cameras") from e
    if not ok or not blink.cameras:
        raise BlinkError("No cameras loaded")
    return blink


async def _load_cameras():
    async with aiohttp.ClientSession() as session:
        blink = await load_cameras(await connect(session))
        return {c_name: camera.attributes for c_name, camera in blink.cameras.items()}


def get_cameras() -> dict:
    return _run(_load_cameras)


async def _set_armed(armed: bool):
    async with aiohttp.ClientSession() as session:
        blink = await connect(session)

        # already in the right state
        if await read_armed(blink) == armed:
            return
        # what do we want to do, then dispatch it
        call = api.request_system_arm if armed else api.request_system_disarm
        await call(blink, NETWORK_ID)

        # didn't succesfully chane
        if await read_armed(blink) != armed:
            raise BlinkError("Blink did not change state")


async def _get_armed():
    async with aiohttp.ClientSession() as session:
        return await read_armed(await connect(session))


def set_armed(armed: bool):
    _run(_set_armed, armed)


def get_armed():
    return _run(_get_armed)


async def login():
    async with aiohttp.ClientSession() as session:
        blink = Blink(session=session)
        blink.auth = Auth({"username": input("Email: "), "password": getpass.getpass()},
                          no_prompt=True, session=session)
        try:
            ok = await blink.start()
        except BlinkTwoFARequiredError:
            ok = await blink.send_2fa_code(input("2FA code: "))
        if not ok:
            raise SystemExit("Login failed")
        save_creds(blink.auth)
        for network_id, info in blink.networks.items():
            print(network_id, info["name"])


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "login":
        if not CREDS_FILE:
            raise SystemExit("Set BLINK_CREDS first")
        asyncio.run(login())
    elif command == "status":
        print("armed" if get_armed() else "disarmed")
    elif command in ("arm", "disarm"):
        set_armed(command == "arm")
    elif command == "cameras":
        for name, info in get_cameras().items():
            print(name, json.dumps(info, indent=2, default=str))

    else:
        raise SystemExit("usage: blink_client.py login|status|arm|disarm|cameras")
