from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace

import pytest

import automation
from automation import desired_state, is_night
from models.models import SleepSchedule

WEEKNIGHT = (time(21), time(7))
WEEKEND = (time(22), time(8))


def schedule(**overrides):
    """The default week (Fri/Sat nights are later), with some days changed"""
    rows = {day: SleepSchedule(weekday=day, sleep=s, wake=w)
            for day in range(7) for s, w in [WEEKEND if day in (4, 5) else WEEKNIGHT]}
    for day, (s, w) in overrides.items():
        rows[int(day[1:])] = SleepSchedule(weekday=int(day[1:]), sleep=s, wake=w)
    return rows


def utc(local: str) -> datetime:
    """A local (HOME_TZ) time as the naive utc the app uses"""
    aware = datetime.fromisoformat(local).replace(tzinfo=automation.HOME_TZ)
    return aware.astimezone(timezone.utc).replace(tzinfo=None)


# 2026-12-07 is a Monday, 2026-12-11 a Friday
@pytest.mark.parametrize("local, night", [
    ("2026-12-07 20:59", False),  # Monday evening, before bed
    ("2026-12-07 21:00", True),
    ("2026-12-08 03:00", True),  # past midnight, still Monday night's window
    ("2026-12-08 06:44", True),
    ("2026-12-08 06:45", False),  # disarms PRE_WAKE before 07:00
    ("2026-12-08 12:00", False),
    ("2026-12-11 21:30", False),  # Friday: bed is 22:00
    ("2026-12-12 07:30", True),  # Saturday morning lie-in, wake 08:00
    ("2026-12-12 07:45", False),
    ("2026-12-14 06:50", False),  # Monday morning, Sunday night's 07:00 wake
    ("2026-07-07 21:30", True),  # summer time, still local 21:00
    ("2026-07-07 20:30", False),
])
def test_is_night(local, night):
    assert is_night(schedule(), utc(local)) is night


def test_is_night_after_midnight_bedtime():
    rows = schedule(d0=(time(0, 30), time(7)))  # Monday "night" starts Tuesday 00:30
    assert not is_night(rows, utc("2026-12-07 23:00"))
    assert is_night(rows, utc("2026-12-08 01:00"))


def test_skipped_night():
    rows = schedule(d0=(None, None))
    assert not is_night(rows, utc("2026-12-07 23:00"))
    assert not is_night(rows, utc("2026-12-08 03:00"))


def test_missing_rows_never_night():
    assert not is_night({}, utc("2026-12-07 23:00"))


def device(is_home, minutes_ago=60):
    return SimpleNamespace(is_home=is_home, last_change=datetime(2026, 12, 7) - timedelta(minutes=minutes_ago))


@pytest.mark.parametrize("devices, night, want", [
    ([device(True)], False, False),  # home, awake: disarmed
    ([device(True)], True, True),  # home, asleep: armed
    ([device(False)], False, True),  # away: armed after the delay
    ([device(False)], True, True),
    ([device(False, minutes_ago=0)], True, None),  # just left: still debouncing
])
def test_desired_state(devices, night, want):
    assert desired_state(devices, datetime(2026, 12, 7), night) is want


# ---- /api/schedule ----

def test_schedule_needs_login(client):
    assert client.get("/api/schedule").status_code == 401
    assert client.put("/api/schedule/0", json={"sleep": "21:00", "wake": "07:00"}).status_code == 401


def test_set_and_get_schedule(logged_in, db):
    response = logged_in.put("/api/schedule/4", json={"sleep": "23:15", "wake": "09:00"})
    assert response.status_code == 200
    assert response.json() == {"weekday": 4, "sleep": "23:15:00", "wake": "09:00:00"}

    row = db.get(SleepSchedule, 4)
    assert (row.sleep, row.wake) == (time(23, 15), time(9))
    assert logged_in.get("/api/schedule").json() == [{"weekday": 4, "sleep": "23:15:00", "wake": "09:00:00"}]


def test_skip_night(logged_in, db):
    logged_in.put("/api/schedule/2", json={"sleep": "21:00", "wake": "07:00"})
    assert logged_in.put("/api/schedule/2", json={"sleep": None, "wake": None}).status_code == 200
    row = db.get(SleepSchedule, 2)
    assert (row.sleep, row.wake) == (None, None)


@pytest.mark.parametrize("weekday, body", [
    (7, {"sleep": "21:00", "wake": "07:00"}),
    (-1, {"sleep": "21:00", "wake": "07:00"}),
    (0, {"sleep": "21:00"}),  # only one of the pair
    (0, {"sleep": "25:00", "wake": "07:00"}),
    (0, {"sleep": "bedtime", "wake": "07:00"}),
])
def test_set_schedule_invalid(logged_in, weekday, body):
    assert logged_in.put(f"/api/schedule/{weekday}", json=body).status_code == 422
