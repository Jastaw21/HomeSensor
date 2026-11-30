import logging
from datetime import timedelta

from sqlalchemy import select

import blink_client

from database import SessionLocal
from models.models import Automation, Device, utc_now

ARM_DELAY = timedelta(minutes=2)
RETRY_DELAY = timedelta(minutes=5)
logger = logging.getLogger("uvicorn.error")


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
    with SessionLocal() as db:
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
