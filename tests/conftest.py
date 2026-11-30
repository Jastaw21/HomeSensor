import os
from pathlib import Path

# the app uses relative paths (static/), so run from the project root wherever pytest was started
os.chdir(Path(__file__).parent.parent)

# these must be set before the app is imported. blank topic = never send a real notification
os.environ["SESSION_SECRET"] = "test-secret"
os.environ["NTFY_TOPIC"] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel

import database

# point the app at a throwaway db, also before it's imported, so tests never touch sensors.db
REAL_DB = database.engine.url.database
database.engine = create_engine("sqlite://")
database.SessionLocal.configure(bind=database.engine)

import api.auth
import api.presence
import main
from api.auth import ph
from api.device_auth import hash_key
from models.models import Device, Sensor, User

USERNAME, PASSWORD = "tester", "test-password"
SENSOR_KEY = "test-sensor-key"
DEVICE_NAME, DEVICE_KEY = "test-phone", "test-device-key"
PASSWORD_HASH = ph.hash(PASSWORD)  # slow on purpose, so only do it once


@pytest.fixture
def engine(tmp_path, monkeypatch):
    """A new, empty database file for each test"""
    test_engine = create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    assert test_engine.url.database != REAL_DB

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(api.auth, "engine", test_engine)
    database.SessionLocal.configure(bind=test_engine)

    SQLModel.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db(engine):
    """Look in the database directly, to check what an endpoint saved"""
    with Session(engine) as session:
        yield session


@pytest.fixture
def seeded(engine):
    """One user, one sensor and one phone"""
    with Session(engine) as session:
        session.add(User(username=USERNAME, hashed_password=PASSWORD_HASH, is_active=True, role="admin"))
        session.add(Sensor(id=1, name="Test sensor", temp_calibration=0, humidity_calibration=0,
                           api_key_hash=hash_key(SENSOR_KEY)))
        session.add(Device(device_name=DEVICE_NAME, key_hash=hash_key(DEVICE_KEY)))
        session.commit()


@pytest.fixture
def client(seeded):
    # https because the session cookie is https only.
    # not used as a context manager, so startup (archiving + scheduler) doesn't run
    return TestClient(main.app, base_url="https://testserver", raise_server_exceptions=False)


@pytest.fixture
def logged_in(client):
    response = client.post("/auth/login", json={"user_name": USERNAME, "password": PASSWORD})
    assert response.status_code == 200
    return client


@pytest.fixture(autouse=True)
def notifications(monkeypatch):
    """Records notifications instead of sending them"""
    sent = []
    monkeypatch.setattr(api.presence, "send_notification", sent.append)
    return sent


@pytest.fixture
def sensor_auth():
    return {"Authorization": f"Bearer {SENSOR_KEY}"}


@pytest.fixture
def device_auth():
    return DEVICE_NAME, DEVICE_KEY
