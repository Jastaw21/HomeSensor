from datetime import datetime
from typing import Optional

from sqlalchemy import table
from sqlmodel import SQLModel, Field


class Sensor(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    temp_calibration: float
    humidity_calibration: float
    api_key_hash: Optional[str] = Field(default=None, unique=True, index=True)


class SensorReading(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    temp: float
    humidity: float
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    sensor_id: Optional[int] = Field(default=None, foreign_key="sensor.id")


class HourlyReading(SQLModel, table=True):
    __tablename__ = "hourly_data"
    timestamp: datetime = Field(default_factory=datetime.utcnow, primary_key=True)
    temp_avg: float
    temp_min: float
    temp_max: float
    humidity_avg: float
    humidity_min: float
    humidity_max: float

    sensor_id: int = Field(default=1, primary_key=True)


class DailyReading(SQLModel, table=True):
    __tablename__ = "daily_data"

    timestamp: datetime = Field(default_factory=datetime.utcnow, primary_key=True)
    temp_avg: float
    temp_min: float
    temp_max: float
    humidity_avg: float
    humidity_min: float
    humidity_max: float

    sensor_id: int = Field(default=1, primary_key=True)


class Log(SQLModel, table=True):
    __tablename__ = "hourly_log"
    id: int | None = Field(default=None, primary_key=True)
    timestamp: str
    message: str


class User(SQLModel, table=True):
    __tablename__ = "user"

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True)
    hashed_password: str
    is_active: bool
    role: str


class Device(SQLModel, table=True):
    __tablename__ = "devices"

    id: int | None = Field(default=None, primary_key=True)
    device_name: str = Field(unique=True)
    key_hash : str
    is_home : bool | None = None
    last_seen : datetime | None = None
    last_change : datetime | None = None

class DeviceLog(SQLModel, table=True):
    __tablename__ = "device_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    device_name: str
    timestamp : datetime
    event : str