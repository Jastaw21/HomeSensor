from datetime import timedelta

from fastapi import APIRouter, Depends, Query

from api.abs_humidity import rh_to_abs_humidity
from api.device_auth import get_current_device
from database import SessionLocal

from models.models import SensorReading, HourlyReading, Sensor, DailyReading, CAMERA_TYPE, utc_now
from sqlalchemy import text, select
from sqlmodel import col

data_router = APIRouter(
    prefix="/api/data",
    tags=["data"]
)

ingest_router = APIRouter(
    prefix="/api/data"
)

# TEMP: keep camera readings out of the existing dashboard endpoints until the
# frontend can tell sensor types apart. Set to False to show everything again.
# Cameras are still readable from /outdoor either way.
HIDE_CAMERAS_FROM_READS = True

# SQL condition on a table with a sensor_id column. Readings with no sensor_id are legacy, so keep them.
VISIBLE_SENSORS = (
    f"(sensor_id IS NULL OR sensor_id NOT IN (SELECT id FROM sensor WHERE sensor_type = '{CAMERA_TYPE}'))"
    if HIDE_CAMERAS_FROM_READS else "1=1"
)


def _get_sensor(db, sensor_id) -> Sensor | None:
    # db.get caches per session, so calling this once per row is cheap
    return db.get(Sensor, sensor_id) if sensor_id else None


def _corrections(sensor: Sensor | None) -> tuple[float, float]:
    """(temp, humidity) calibration offsets, 0.0 when unknown."""
    if sensor is None:
        return 0.0, 0.0
    return sensor.temp_calibration or 0.0, sensor.humidity_calibration or 0.0


def _sensor_dict(sensor: Sensor | None) -> dict | None:
    if sensor is None:
        return None
    return {
        "id": sensor.id,
        "name": sensor.name,
        "temp_calibration": sensor.temp_calibration,
        "humidity_calibration": sensor.humidity_calibration,
        "sensor_type": sensor.sensor_type if sensor.sensor_type is not None else "n/a",
    }


@ingest_router.post("")
def receive_data(reading: SensorReading, sensor: Sensor = Depends(get_current_device)):
    with SessionLocal() as s:
        reading.sensor_id = sensor.id
        s.add(reading)
        s.commit()
        s.refresh(reading)
        return {"status": "ok", "id": reading.id}


# noinspection PyUnresolvedReferences
@data_router.get("/hourly")
def get_hourly_readings():
    row_number = int(14 * 24)
    with SessionLocal() as db:
        readings = db.execute(
            select(HourlyReading)
            .where(text(VISIBLE_SENSORS))
            .order_by(col(HourlyReading.timestamp).desc())
            .limit(int(row_number))
        ).scalars().all()
        results = []
        for r in readings:
            sensor = _get_sensor(db, r.sensor_id)
            temp_correction, humidity_correction = _corrections(sensor)
            results.append({
                "timestamp": r.timestamp,
                "temp_avg": r.temp_avg + temp_correction,
                "temp_min": r.temp_min + temp_correction,
                "temp_max": r.temp_max + temp_correction,
                "humidity_avg": r.humidity_avg + humidity_correction,
                "humidity_min": r.humidity_min + humidity_correction,
                "humidity_max": r.humidity_max + humidity_correction,
                "sensor": _sensor_dict(sensor)
            })

        return results


def _daily_abs_humidity(db, since) -> dict[tuple[str, int], tuple[float, float, float]]:
    """(min, max, avg) absolute humidity in g/m³ per (day 'YYYY-MM-DD', sensor_id), from `since` on.

    Absolute humidity depends on temp and humidity together, so it can't be made from the daily
    min/max columns. Instead convert each hour's (calibrated) averages, then take the day's spread of those.
    """
    rows = db.execute(
        text(
            "SELECT timestamp, sensor_id, temp_avg, humidity_avg FROM hourly_data "
            f"WHERE timestamp >= :since AND {VISIBLE_SENSORS}"
        ),  # type: ignore
        {"since": since},
    )
    corrections: dict[int, tuple[float, float]] = {}  # per sensor; looking it up per row is slow
    by_day: dict[tuple[str, int], list[float]] = {}
    for r in rows:
        if r.sensor_id not in corrections:
            corrections[r.sensor_id] = _corrections(_get_sensor(db, r.sensor_id))
        temp_correction, humidity_correction = corrections[r.sensor_id]
        value = rh_to_abs_humidity(r.temp_avg + temp_correction, r.humidity_avg + humidity_correction)
        by_day.setdefault((str(r.timestamp)[:10], r.sensor_id), []).append(value)
    return {key: (min(v), max(v), sum(v) / len(v)) for key, v in by_day.items()}


# noinspection PyUnresolvedReferences
@data_router.get("/daily")
def get_daily_readings():
    row_number = 364

    with SessionLocal() as db:
        readings = db.execute(
            select(DailyReading)
            .where(text(VISIBLE_SENSORS))
            .order_by(col(DailyReading.timestamp).desc())
            .limit(int(row_number))
        ).scalars().all()
        oldest_day = readings[-1].timestamp.strftime("%Y-%m-%d") if readings else None
        abs_humidity = _daily_abs_humidity(db, oldest_day) if readings else {}
        results = []
        for r in readings:
            sensor = _get_sensor(db, r.sensor_id)
            temp_correction, humidity_correction = _corrections(sensor)
            ah_min, ah_max, ah_avg = abs_humidity.get((r.timestamp.strftime("%Y-%m-%d"), r.sensor_id),
                                                      (None, None, None))
            results.append({
                "timestamp": r.timestamp,
                "temp_avg": r.temp_avg + temp_correction,
                "temp_min": r.temp_min + temp_correction,
                "temp_max": r.temp_max + temp_correction,
                "humidity_avg": r.humidity_avg + humidity_correction,
                "humidity_min": r.humidity_min + humidity_correction,
                "humidity_max": r.humidity_max + humidity_correction,
                "abs_humidity_avg": ah_avg,
                "abs_humidity_min": ah_min,
                "abs_humidity_max": ah_max,
                "sensor": _sensor_dict(sensor)
            })

        return results


# noinspection PyUnresolvedReferences
@data_router.get("/granular")
def get_granular_readings():
    # get the last 14 days of data
    row_number = int(14 * 24 * (60 / 5))  # assuming 5 minute readings
    with SessionLocal() as db:
        readings = db.execute(
            select(SensorReading)
            .where(text(VISIBLE_SENSORS))
            .order_by(col(SensorReading.timestamp).desc())
            .limit(int(row_number))
        ).scalars().all()
        result = []
        for r in readings:
            sensor = _get_sensor(db, r.sensor_id)
            temp_correction, humidity_correction = _corrections(sensor)
            result.append({
                "id": r.id,
                "temp": r.temp + temp_correction,
                "humidity": r.humidity + humidity_correction,
                "timestamp": r.timestamp,
                "sensor_id": r.sensor_id,
                "sensor": sensor.name if sensor else None,
                "sensor_type": sensor.sensor_type if sensor and sensor.sensor_type is not None else "n/a"
            })
        return result


@data_router.get("/absolute-humidity")
def get_absolute_humidity_readings():
    raw = get_granular_readings()
    results = []
    for r in raw:
        results.append(
            {
                "id": r["id"],
                "temp": r["temp"],
                "abs_humidity": rh_to_abs_humidity(r["temp"], r["humidity"]),
                "timestamp": r["timestamp"],
                "sensor_id": r["sensor_id"],
                "sensor": r["sensor"]
            }
        )
    return results


# lookup dict for hours ago, to granularity of data to retrieve
HISTORY_DATA_STEPS = [
    {24: "full"},
    {24 * 7: "hourly"}
]


# noinspection PyUnresolvedReferences
@data_router.get("/consol")
def get_scaled_data(hours: int):
    granular_hours_to_retrieve = min(24, hours)
    remaining_hourly_hours_to_retrieve = hours - granular_hours_to_retrieve

    with SessionLocal() as db:
        full_granular_readings = db.execute(
            text(
                "SELECT * "
                "FROM sensorreading "
                f"WHERE timestamp >= datetime('now', '-{granular_hours_to_retrieve} hour') "
                f"AND {VISIBLE_SENSORS} "
                "ORDER BY timestamp DESC "
            )  # type: ignore
        )  # type: ignore

        hourly_readings = db.execute(
            text(
                "SELECT temp_avg as temp, "
                "humidity_avg as humidity, "
                "timestamp, "
                "sensor_id "
                "FROM hourly_data "
                f"WHERE timestamp < datetime('now', '-{granular_hours_to_retrieve} hour') "
                "AND timestamp >= datetime("
                f"'now', '-{granular_hours_to_retrieve + remaining_hourly_hours_to_retrieve} hour') "
                f"AND {VISIBLE_SENSORS} "
                "ORDER BY timestamp desc"

            )  # type: ignore
        )

        results = []
        for reading in hourly_readings:
            sensor = _get_sensor(db, reading.sensor_id)
            temp_correction, humidity_correction = _corrections(sensor)
            results.append({
                "temp": reading.temp + temp_correction,
                "humidity": reading.humidity + humidity_correction,
                "timestamp": reading.timestamp,
                "sensor_id": reading.sensor_id,
                "sensor": _sensor_dict(sensor)
            })

        for reading in full_granular_readings:
            sensor = _get_sensor(db, reading.sensor_id)
            temp_correction, humidity_correction = _corrections(sensor)
            results.append({
                "temp": reading.temp + temp_correction,
                "humidity": reading.humidity + humidity_correction,
                "timestamp": reading.timestamp,
                "sensor_id": reading.sensor_id,
                "sensor": _sensor_dict(sensor)
            }
            )

        results.sort(key=lambda x: x["timestamp"], reverse=True)

        return results


@data_router.get("/record")
def get_record(is_temp_query: bool, high: bool):
    func = "MAX" if high else "MIN"
    with SessionLocal() as db:
        if is_temp_query:
            result = db.execute(
                text(
                    "SELECT temp, humidity, timestamp FROM sensorreading "
                    f"WHERE temp = (SELECT {func}(temp) FROM sensorreading WHERE {VISIBLE_SENSORS}) "
                    f"AND {VISIBLE_SENSORS} "
                    "ORDER BY timestamp DESC LIMIT 1")  # type: ignore
            ).first()  # type: ignore
            if not result:
                return {}
            return {"temp": result[0], "humidity": result[1], "timestamp": result[2]}
        else:
            result = db.execute(text(
                "SELECT temp, humidity, timestamp FROM sensorreading "
                f"WHERE humidity = (SELECT {func}(humidity) FROM sensorreading WHERE {VISIBLE_SENSORS}) "
                f"AND {VISIBLE_SENSORS} "
                "ORDER BY timestamp DESC LIMIT 1")  # type: ignore

            ).first()  # type: ignore
            if not result:
                return {}
            return {"temp": result[0], "humidity": result[1], "timestamp": result[2]}


@data_router.post("/sensors")
def create_sensor(sensor: Sensor):
    with SessionLocal() as db:
        db.add(sensor)
        db.commit()
        db.refresh(sensor)
        return sensor


@data_router.get("/records")
def get_records():
    with SessionLocal() as db:
        high_temp_record = db.execute(text(
            f"SELECT temp, timestamp FROM sensorreading WHERE {VISIBLE_SENSORS} "
            "ORDER BY temp DESC LIMIT 1")  # type: ignore
        ).one()
        low_temp_record = db.execute(text(
            f"SELECT temp, timestamp FROM sensorreading WHERE {VISIBLE_SENSORS} "
            "ORDER BY temp ASC LIMIT 1")  # type: ignore
        ).one()
        high_humidity_record = db.execute(text(
            f"SELECT humidity, timestamp FROM sensorreading WHERE {VISIBLE_SENSORS} "
            "ORDER BY humidity DESC LIMIT 1")  # type: ignore
        ).one()
        low_humidity_record = db.execute(text(
            f"SELECT humidity, timestamp FROM sensorreading WHERE {VISIBLE_SENSORS} "
            "ORDER BY humidity ASC LIMIT 1")  # type: ignore
        ).one()

    return [
        {
            "value": high_temp_record[0],
            "timestamp": high_temp_record[1],
            "type": "high_temp"
        },
        {
            "value": low_temp_record[0],
            "timestamp": low_temp_record[1],
            "type": "low_temp"
        },
        {
            "value": high_humidity_record[0],
            "timestamp": high_humidity_record[1],
            "type": "high_humidity"
        },
        {
            "value": low_humidity_record[0],
            "timestamp": low_humidity_record[1],
            "type": "low_humidity"
        }
    ]


# TEMP: camera temps on their own until the dashboard can show them properly
@data_router.get("/outdoor")
def get_camera_readings(hours: int = Query(24 * 7, ge=1, le=24 * 366)):
    since = utc_now() - timedelta(hours=hours)
    with SessionLocal() as db:
        rows = db.execute(
            select(SensorReading, Sensor)
            .join(Sensor, col(Sensor.id) == col(SensorReading.sensor_id))
            .where(Sensor.sensor_type == CAMERA_TYPE, col(SensorReading.timestamp) >= since)
            .order_by(col(SensorReading.timestamp).desc())
        ).all()
        return [
            {
                "temp": r.temp + _corrections(sensor)[0],
                "timestamp": r.timestamp,
                "sensor_id": r.sensor_id,
                "sensor": _sensor_dict(sensor),
            }
            for r, sensor in rows
        ]


@data_router.get("/sensors")
def get_sensors(sensor_type: str | None = None):
    """Sensors of one type, or with no type given, every sensor but the cameras (indoor sensors have no type)."""
    with SessionLocal() as db:
        results = db.scalars(select(Sensor)).all()
        if sensor_type is not None:
            results = [res for res in results if res.sensor_type == sensor_type]
        elif HIDE_CAMERAS_FROM_READS:
            results = [res for res in results if res.sensor_type != CAMERA_TYPE]
        return [_sensor_dict(res) for res in results]
