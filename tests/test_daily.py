from datetime import datetime

import pytest

from api.abs_humidity import rh_to_abs_humidity
from models.models import DailyReading, HourlyReading, Sensor

DAY = datetime(2026, 12, 1)


def hourly(hour, temp, humidity, sensor_id=1):
    return HourlyReading(timestamp=DAY.replace(hour=hour), sensor_id=sensor_id,
                         temp_avg=temp, temp_min=temp, temp_max=temp,
                         humidity_avg=humidity, humidity_min=humidity, humidity_max=humidity)


def test_daily_abs_humidity(logged_in, db):
    db.add(DailyReading(timestamp=DAY, sensor_id=1, temp_avg=17.5, temp_min=15, temp_max=20,
                        humidity_avg=55, humidity_min=50, humidity_max=60))
    db.add_all([hourly(6, 15, 60), hourly(18, 20, 50),
                hourly(18, 30, 90, sensor_id=2)])  # another sensor, mustn't be mixed in
    db.add(Sensor(id=2, name="Other", temp_calibration=0, humidity_calibration=0))
    db.commit()

    [row] = logged_in.get("/api/data/daily").json()

    morning, evening = rh_to_abs_humidity(15, 60), rh_to_abs_humidity(20, 50)
    assert row["abs_humidity_min"] == pytest.approx(min(morning, evening))
    assert row["abs_humidity_max"] == pytest.approx(max(morning, evening))
    assert row["abs_humidity_avg"] == pytest.approx((morning + evening) / 2)


def test_daily_abs_humidity_is_calibrated(logged_in, db):
    sensor = db.get(Sensor, 1)
    sensor.temp_calibration, sensor.humidity_calibration = 1, -5
    db.add(DailyReading(timestamp=DAY, sensor_id=1, temp_avg=15, temp_min=15, temp_max=15,
                        humidity_avg=60, humidity_min=60, humidity_max=60))
    db.add(hourly(6, 15, 60))
    db.commit()

    [row] = logged_in.get("/api/data/daily").json()

    assert row["abs_humidity_avg"] == pytest.approx(rh_to_abs_humidity(16, 55))


def test_daily_abs_humidity_without_hourly_data(logged_in, db):
    db.add(DailyReading(timestamp=DAY, sensor_id=1, temp_avg=15, temp_min=15, temp_max=15,
                        humidity_avg=60, humidity_min=60, humidity_max=60))
    db.commit()

    [row] = logged_in.get("/api/data/daily").json()

    assert row["abs_humidity_avg"] is None


def test_daily_returns_all_time(logged_in, db):
    """No row limit: two sensors for a year used to be cut to the last ~6 months"""
    from datetime import timedelta
    db.add(Sensor(id=2, name="Other", temp_calibration=0, humidity_calibration=0))
    db.add_all([DailyReading(timestamp=DAY - timedelta(days=d), sensor_id=s, temp_avg=15, temp_min=15, temp_max=15,
                             humidity_avg=60, humidity_min=60, humidity_max=60)
                for d in range(365) for s in (1, 2)])
    db.commit()

    assert len(logged_in.get("/api/data/daily").json()) == 730
