from datetime import datetime, timezone

from sqlmodel import SQLModel, Field


def utc_now() -> datetime:
    """Current UTC time without tzinfo, matching the naive timestamps stored in the db"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Sensor(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    temp_calibration: float
    humidity_calibration: float
    api_key_hash: str | None = Field(default=None, unique=True, index=True)


class SensorReading(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    temp: float
    humidity: float
    timestamp: datetime = Field(default_factory=utc_now)
    sensor_id: int | None = Field(default=None, foreign_key="sensor.id")


class HourlyReading(SQLModel, table=True):
    __tablename__ = "hourly_data"  # type: ignore
    timestamp: datetime = Field(default_factory=utc_now, primary_key=True)
    temp_avg: float
    temp_min: float
    temp_max: float
    humidity_avg: float
    humidity_min: float
    humidity_max: float

    sensor_id: int = Field(default=1, primary_key=True)


class DailyReading(SQLModel, table=True):
    __tablename__ = "daily_data"  # type: ignore

    timestamp: datetime = Field(default_factory=utc_now, primary_key=True)
    temp_avg: float
    temp_min: float
    temp_max: float
    humidity_avg: float
    humidity_min: float
    humidity_max: float

    sensor_id: int = Field(default=1, primary_key=True)


class Log(SQLModel, table=True):
    __tablename__ = "hourly_log"  # type: ignore
    id: int | None = Field(default=None, primary_key=True)
    timestamp: str
    message: str


class User(SQLModel, table=True):
    __tablename__ = "user"  # type: ignore

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True)
    hashed_password: str
    is_active: bool
    role: str


class Device(SQLModel, table=True):
    __tablename__ = "devices"  # type: ignore

    id: int | None = Field(default=None, primary_key=True)
    device_name: str = Field(unique=True)
    key_hash: str
    is_home: bool | None = None
    last_seen: datetime | None = None
    last_change: datetime | None = None


class DeviceLog(SQLModel, table=True):
    __tablename__ = "device_logs"  # type: ignore

    id: int | None = Field(default=None, primary_key=True)
    device_name: str
    timestamp: datetime
    event: str
