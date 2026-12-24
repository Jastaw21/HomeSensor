from datetime import timedelta

import pytest

from api.data import MAX_POINTS_PER_SENSOR, bucket_minutes_for
from models.models import HourlyReading, SensorReading, utc_now


@pytest.mark.parametrize("hours, minutes", [
    (6, 0), (24, 0), (48, 0),  # raw
    (168, 30), (24 * 31, 180), (8735, 24 * 60),
])
def test_bucket_size(hours, minutes):
    assert bucket_minutes_for(hours) == minutes


@pytest.mark.parametrize("hours", [1, 6, 24, 48, 168, 24 * 31, 24 * 90, 8735])
def test_bucket_size_keeps_points_down(hours):
    minutes = bucket_minutes_for(hours) or 5
    assert hours * 60 / minutes <= MAX_POINTS_PER_SENSOR


def test_short_range_is_raw(logged_in, db):
    now = utc_now()
    db.add_all([SensorReading(temp=20, humidity=50, timestamp=now - timedelta(minutes=m), sensor_id=1)
                for m in (5, 10, 15)])
    db.add(SensorReading(temp=0, humidity=0, timestamp=now - timedelta(hours=7), sensor_id=1))  # too old
    db.commit()

    response = logged_in.get("/api/data/consol", params={"hours": 6})

    assert response.headers["X-Bucket-Minutes"] == "0"
    assert len(response.json()) == 3


def test_long_range_averages_buckets(logged_in, db):
    """A year: one row per sensor per day, from hourly_data for old days and raw readings for the last day"""
    now = utc_now()
    old_day = (now - timedelta(days=10)).replace(hour=0, minute=0, second=0, microsecond=0)
    db.add_all([HourlyReading(timestamp=old_day.replace(hour=h), sensor_id=1, temp_avg=t, temp_min=t, temp_max=t,
                              humidity_avg=50, humidity_min=50, humidity_max=50)
                for h, t in ((1, 10), (2, 20))])
    db.add_all([SensorReading(temp=t, humidity=60, timestamp=now, sensor_id=1)  # same moment, so same day
                for t in (18, 22)])
    db.commit()

    response = logged_in.get("/api/data/consol", params={"hours": 8735})

    assert response.headers["X-Bucket-Minutes"] == str(24 * 60)
    newest, oldest = response.json()
    assert oldest["timestamp"] == old_day.strftime("%Y-%m-%d %H:%M:%S")
    assert oldest["temp"] == pytest.approx(15)
    assert newest["temp"] == pytest.approx(20)
    assert newest["humidity"] == pytest.approx(60)


def test_hours_is_validated(logged_in):
    assert logged_in.get("/api/data/consol", params={"hours": 0}).status_code == 422
