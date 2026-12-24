from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response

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
    """Every day on record (a few hundred rows a year per sensor)"""
    with SessionLocal() as db:
        readings = db.execute(
            select(DailyReading)
            .where(text(VISIBLE_SENSORS))
            .order_by(col(DailyReading.timestamp).desc())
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
def get_absolute_humidity_readings(
        hours: int = Query(24 * 7, ge=1, le=24 * 366),
        bucket_hours: int = Query(6, ge=1, le=24),
):
    """Mean absolute humidity (g/m³) per sensor, in fixed UTC buckets of bucket_hours (00:00, 06:00, ... for 6).

    Worked out from every raw reading, after calibration, rather than from averaged temp and humidity.
    timestamp is the start of the bucket; the newest bucket may still be filling.
    """
    if 24 % bucket_hours:
        raise HTTPException(422, "bucket_hours must divide 24")

    with SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT strftime('%Y-%m-%d ', timestamp) "
                "|| printf('%02d', CAST(strftime('%H', timestamp) AS INTEGER) / :bucket * :bucket) "
                "|| ':00:00' AS bucket, "
                "sensor_id, temp, humidity "
                "FROM sensorreading "
                "WHERE timestamp >= datetime('now', :since) "
                f"AND {VISIBLE_SENSORS}"
            ),
            {"bucket": bucket_hours, "since": f"-{hours} hours"},
        )

        # (bucket, sensor_id) -> [sum, count]
        totals: dict[tuple[str, int | None], list] = defaultdict(lambda: [0.0, 0])
        corrections = {}
        for bucket, sensor_id, temp, humidity in rows:
            if sensor_id not in corrections:
                corrections[sensor_id] = _corrections(_get_sensor(db, sensor_id))
            temp_correction, humidity_correction = corrections[sensor_id]
            total = totals[(bucket, sensor_id)]
            total[0] += rh_to_abs_humidity(temp + temp_correction, humidity + humidity_correction)
            total[1] += 1

        return [
            {
                "timestamp": bucket,
                "abs_humidity": total / count,
                "count": count,
                "sensor_id": sensor_id,
                "sensor": _sensor_dict(_get_sensor(db, sensor_id)),
            }
            for (bucket, sensor_id), (total, count) in sorted(totals.items(), key=lambda kv: kv[0][0])
        ]


# Bucket sizes for /consol, smallest first. 0 = raw readings (one every ~5 minutes).
BUCKET_MINUTES = [0, 15, 30, 60, 3 * 60, 6 * 60, 12 * 60, 24 * 60]
RAW_READING_MINUTES = 5
MAX_POINTS_PER_SENSOR = 600  # plenty for a chart a few hundred pixels wide
RAW_HOURS = 24  # hourly_data lags the raw readings by up to ~2h, so use raw for the most recent day


def bucket_minutes_for(hours: int) -> int:
    """The smallest bucket that keeps a chart of `hours` under MAX_POINTS_PER_SENSOR points per sensor.

    6h-48h stays raw, 7 days is 30 min, a month 3h, a year 1 day.
    """
    for minutes in BUCKET_MINUTES:
        if hours * 60 / (minutes or RAW_READING_MINUTES) <= MAX_POINTS_PER_SENSOR:
            return minutes
    return BUCKET_MINUTES[-1]


def _sql_time(epoch_seconds: int) -> str:
    """Epoch seconds as a timestamp string that compares correctly with the stored (naive UTC) ones."""
    return datetime.fromtimestamp(epoch_seconds, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# noinspection PyUnresolvedReferences
@data_router.get("/consol")
def get_scaled_data(response: Response, hours: int = Query(ge=1, le=24 * 366)):
    """Average temp and humidity per sensor over the last `hours`, in buckets sized for the time span.

    Each row's timestamp is the start of its bucket (or the reading's own time when raw).
    The bucket size is sent in the X-Bucket-Minutes header.
    """
    bucket_minutes = bucket_minutes_for(hours)
    response.headers["X-Bucket-Minutes"] = str(bucket_minutes)
    now = int(utc_now().replace(tzinfo=timezone.utc).timestamp())

    if bucket_minutes == 0:
        query = (
            "SELECT timestamp, sensor_id, temp, humidity FROM sensorreading "
            f"WHERE timestamp >= :start AND {VISIBLE_SENSORS} "
            "ORDER BY timestamp DESC"
        )
        params = {"start": _sql_time(now - hours * 3600)}
    else:
        bucket = bucket_minutes * 60

        def align(t):  # down to a bucket boundary, so no bucket is half one source, half the other
            return t // bucket * bucket

        # buckets of an hour or more can use hourly_data for anything older than RAW_HOURS
        cutoff = align(now - RAW_HOURS * 3600) if bucket_minutes >= 60 else 0
        query = (
            "WITH points AS ("
            " SELECT timestamp, sensor_id, temp_avg AS temp, humidity_avg AS humidity FROM hourly_data"
            " WHERE timestamp >= :start AND timestamp < :cutoff"
            " UNION ALL"
            " SELECT timestamp, COALESCE(sensor_id, 1), temp, humidity FROM sensorreading"
            " WHERE timestamp >= :start AND timestamp >= :cutoff"
            ") "
            "SELECT datetime(CAST(strftime('%s', timestamp) AS INTEGER) / :bucket * :bucket, 'unixepoch')"
            " AS timestamp, sensor_id, AVG(temp) AS temp, AVG(humidity) AS humidity "
            f"FROM points WHERE {VISIBLE_SENSORS} "
            "GROUP BY 1, sensor_id ORDER BY 1 DESC"
        )
        params = {"start": _sql_time(align(now - hours * 3600)), "cutoff": _sql_time(cutoff), "bucket": bucket}

    with SessionLocal() as db:
        sensors: dict[int | None, Sensor | None] = {}  # looking the sensor up per row is slow
        results = []
        for r in db.execute(text(query), params):  # type: ignore
            if r.sensor_id not in sensors:
                sensors[r.sensor_id] = _get_sensor(db, r.sensor_id)
            sensor = sensors[r.sensor_id]
            temp_correction, humidity_correction = _corrections(sensor)
            results.append({
                "temp": r.temp + temp_correction,
                "humidity": r.humidity + humidity_correction,
                "timestamp": r.timestamp,
                "sensor_id": r.sensor_id,
                "sensor": _sensor_dict(sensor)
            })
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
