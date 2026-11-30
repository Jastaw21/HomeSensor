from datetime import timedelta

import pytest
from sqlmodel import select

import main
from models.models import Device, DeviceLog, Sensor, SensorReading, utc_now
from tests.conftest import DEVICE_KEY, DEVICE_NAME, PASSWORD, USERNAME

AT_HOME = {"_type": "location", "inregions": ["Home"]}
AWAY = {"_type": "location"}
ENTER = {"_type": "transition", "desc": "Home", "event": "enter"}
LEAVE = {"_type": "transition", "desc": "Home", "event": "leave"}


def test_every_post_endpoint_is_covered():
    """Fails when a POST endpoint is added, as a reminder to write tests for it"""
    posts = {path for path, methods in main.app.openapi()["paths"].items() if "post" in methods}
    assert posts == {"/auth/login", "/auth/logout", "/api/data", "/api/data/sensors", "/api/presence"}


# ---- POST /auth/login ----

def test_login(client):
    response = client.post("/auth/login", json={"user_name": USERNAME, "password": PASSWORD})

    assert response.status_code == 200
    assert response.json() == {"user_name": USERNAME}
    assert client.get("/auth/me").json() == {"user_name": USERNAME}


@pytest.mark.parametrize("user_name, password", [(USERNAME, "wrong"), ("nobody", PASSWORD)])
def test_login_rejected(client, user_name, password):
    response = client.post("/auth/login", json={"user_name": user_name, "password": password})

    assert response.status_code == 401
    assert client.get("/auth/me").status_code == 401


@pytest.mark.parametrize("body", [
    {},
    {"user_name": USERNAME},
    {"user_name": "", "password": PASSWORD},
    {"user_name": USERNAME, "password": "x" * 257},
])
def test_login_invalid_body(client, body):
    assert client.post("/auth/login", json=body).status_code == 422


# ---- POST /auth/logout ----

def test_logout(logged_in):
    response = logged_in.post("/auth/logout")

    assert response.status_code == 200
    assert logged_in.get("/auth/me").status_code == 401


# ---- POST /api/data ----

def test_post_reading(client, db, sensor_auth):
    response = client.post("/api/data", json={"temp": 19.4, "humidity": 63.2}, headers=sensor_auth)

    assert response.status_code == 200
    reading = db.exec(select(SensorReading)).one()
    assert response.json() == {"status": "ok", "id": reading.id}
    assert (reading.temp, reading.humidity, reading.sensor_id) == (19.4, 63.2, 1)
    # utc, with no timezone attached
    assert reading.timestamp.tzinfo is None
    assert abs(utc_now() - reading.timestamp) < timedelta(seconds=30)


def test_post_reading_sensor_comes_from_key(client, db, sensor_auth):
    body = {"temp": 19.4, "humidity": 63.2, "sensor_id": 99}
    assert client.post("/api/data", json=body, headers=sensor_auth).status_code == 200
    assert db.exec(select(SensorReading)).one().sensor_id == 1


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic wrong"}])
def test_post_reading_needs_key(client, db, headers):
    response = client.post("/api/data", json={"temp": 19.4, "humidity": 63.2}, headers=headers)

    assert response.status_code == 401
    assert db.exec(select(SensorReading)).all() == []


@pytest.mark.xfail(strict=True, reason="known bug: returns 500, table models skip validation")
@pytest.mark.parametrize("body", [{}, {"temp": 19.4}, {"temp": "abc", "humidity": 63.2}])
def test_post_reading_invalid_body(client, sensor_auth, body):
    assert client.post("/api/data", json=body, headers=sensor_auth).status_code == 422


# ---- POST /api/data/sensors ----

def test_create_sensor(logged_in, db):
    body = {"name": "Loft", "temp_calibration": 0.5, "humidity_calibration": -1}
    response = logged_in.post("/api/data/sensors", json=body)

    assert response.status_code == 200
    sensor = db.get(Sensor, response.json()["id"])
    assert (sensor.name, sensor.temp_calibration, sensor.humidity_calibration) == ("Loft", 0.5, -1)


def test_create_sensor_needs_login(client, db):
    body = {"name": "Loft", "temp_calibration": 0, "humidity_calibration": 0}

    assert client.post("/api/data/sensors", json=body).status_code == 401
    assert len(db.exec(select(Sensor)).all()) == 1


@pytest.mark.xfail(strict=True, reason="known bug: returns 500, table models skip validation")
def test_create_sensor_invalid_body(logged_in):
    assert logged_in.post("/api/data/sensors", json={}).status_code == 422


# ---- POST /api/presence ----

def get_device(db):
    return db.exec(select(Device)).one()


@pytest.mark.parametrize("message, is_home", [(AT_HOME, True), (AWAY, False), (ENTER, True), (LEAVE, False)])
def test_presence(client, db, device_auth, notifications, message, is_home):
    response = client.post("/api/presence", json=message, auth=device_auth)

    assert response.status_code == 200
    assert response.json() == []  # owntracks expects a list
    device = get_device(db)
    assert device.is_home is is_home
    assert device.last_seen is not None
    assert device.last_change is not None
    assert len(db.exec(select(DeviceLog)).all()) == 1
    assert notifications == [is_home]


def test_presence_notifies_once_per_change(client, db, device_auth, notifications):
    for message in (AT_HOME, ENTER, AT_HOME, LEAVE, AWAY):
        assert client.post("/api/presence", json=message, auth=device_auth).status_code == 200

    assert notifications == [True, False]
    # transitions are always logged, repeated locations aren't
    events = [log.event for log in db.exec(select(DeviceLog).order_by(DeviceLog.id))]
    assert events == ["Location log home True", "enter", "leave"]


def test_presence_logs_again_after_interval(client, db, device_auth, notifications):
    client.post("/api/presence", json=AT_HOME, auth=device_auth)
    log = db.exec(select(DeviceLog)).one()
    log.timestamp -= timedelta(minutes=6)
    db.commit()

    client.post("/api/presence", json=AT_HOME, auth=device_auth)

    assert len(db.exec(select(DeviceLog)).all()) == 2
    assert notifications == [True]


@pytest.mark.parametrize("message", [
    {},
    {"_type": "lwt"},
    {"_type": "transition", "desc": "Work", "event": "enter"},
])
def test_presence_ignores_other_messages(client, db, device_auth, notifications, message):
    response = client.post("/api/presence", json=message, auth=device_auth)

    assert response.status_code == 200
    assert get_device(db).last_seen is None
    assert db.exec(select(DeviceLog)).all() == []
    assert notifications == []


@pytest.mark.parametrize("auth", [None, (DEVICE_NAME, "wrong"), ("nobody", DEVICE_KEY)])
def test_presence_needs_key(client, db, notifications, auth):
    response = client.post("/api/presence", json=AT_HOME, auth=auth)

    assert response.status_code == 401
    assert get_device(db).is_home is None
    assert notifications == []


def test_presence_invalid_body(client, device_auth):
    assert client.post("/api/presence", json=["not", "a", "dict"], auth=device_auth).status_code == 422
