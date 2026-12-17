from datetime import timedelta

import pytest

from api.abs_humidity import rh_to_abs_humidity
from models.models import CAMERA_TYPE, Sensor, SensorReading, utc_now

URL = "/api/data/absolute-humidity"


def _bucket_start(t, hours=6):
    return t.replace(hour=t.hour // hours * hours, minute=0, second=0, microsecond=0)


def test_needs_login(client):
    assert client.get(URL).status_code == 401


def test_averages_per_bucket_and_sensor(logged_in, db):
    db.add(Sensor(id=2, name="Calibrated", temp_calibration=1.0, humidity_calibration=-5.0))
    # mid-bucket, so both readings land in the same 6h bucket
    t = _bucket_start(utc_now() - timedelta(hours=12)) + timedelta(hours=3)
    db.add_all([
        SensorReading(temp=20, humidity=50, timestamp=t, sensor_id=1),
        SensorReading(temp=22, humidity=60, timestamp=t + timedelta(minutes=5), sensor_id=1),
        SensorReading(temp=20, humidity=50, timestamp=t, sensor_id=2),
    ])
    db.commit()

    rows = logged_in.get(URL).json()

    by_sensor = {r["sensor_id"]: r for r in rows}
    assert len(rows) == 2
    one = by_sensor[1]
    assert one["timestamp"] == _bucket_start(t).strftime("%Y-%m-%d %H:%M:%S")
    assert one["count"] == 2
    assert one["abs_humidity"] == pytest.approx((rh_to_abs_humidity(20, 50) + rh_to_abs_humidity(22, 60)) / 2)
    assert one["sensor"]["name"] == "Test sensor"
    # calibration is applied before converting
    assert by_sensor[2]["abs_humidity"] == pytest.approx(rh_to_abs_humidity(21, 45))


def test_splits_buckets_and_respects_hours(logged_in, db):
    now = utc_now()
    start = _bucket_start(now - timedelta(hours=24))
    db.add_all([
        SensorReading(temp=20, humidity=50, timestamp=start + timedelta(hours=1), sensor_id=1),
        SensorReading(temp=20, humidity=50, timestamp=start + timedelta(hours=7), sensor_id=1),
        SensorReading(temp=20, humidity=50, timestamp=now - timedelta(days=30), sensor_id=1),
    ])
    db.commit()

    rows = logged_in.get(URL, params={"hours": 48}).json()
    assert [r["timestamp"] for r in rows] == [
        start.strftime("%Y-%m-%d %H:%M:%S"),
        (start + timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S"),
    ]
    assert len(logged_in.get(URL, params={"hours": 24 * 60}).json()) == 3


def test_hides_cameras(logged_in, db):
    db.add(Sensor(id=3, name="Cam", temp_calibration=0, humidity_calibration=0, sensor_type=CAMERA_TYPE))
    db.add(SensorReading(temp=5, humidity=80, timestamp=utc_now() - timedelta(hours=1), sensor_id=3))
    db.commit()
    assert logged_in.get(URL).json() == []


@pytest.mark.parametrize("params", [{"bucket_hours": 5}, {"bucket_hours": 0}, {"hours": 0}])
def test_rejects_bad_params(logged_in, params):
    assert logged_in.get(URL, params=params).status_code == 422
