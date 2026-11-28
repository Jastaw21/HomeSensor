from fastapi import APIRouter, Depends

from api.abs_humidity import rh_to_abs_humidity
from api.device_auth import get_current_device
from database import SessionLocal

from models.models import SensorReading, HourlyReading, Sensor, DailyReading
from sqlalchemy import text, select

data_router = APIRouter(
    prefix="/api/data"
    , tags=["data"]
)

ingest_router = APIRouter(
    prefix="/api/data"
)

@ingest_router.post("")
def receive_data(reading: SensorReading, sensor: Sensor = Depends(get_current_device)):
    with SessionLocal() as s:
        reading.sensor_id = sensor.id
        s.add(reading)
        s.commit()
        s.refresh(reading)
        return {"status": "ok", "id": reading.id}


@data_router.get("/hourly")
def get_hourly_readings():
    row_number = int(14 * 24)
    with SessionLocal() as db:
        readings = db.execute(
            select(HourlyReading)
            .order_by(HourlyReading.timestamp.desc())
            .limit(int(row_number))
        ).scalars().all()
        results = []
        for r in readings:
            sensor = db.get(Sensor, r.sensor_id) if r.sensor_id else None
            temp_correction = sensor.temp_calibration if sensor and sensor.temp_calibration else 0.0
            humidity_correction = sensor.humidity_calibration if sensor and sensor.humidity_calibration else 0.0
            results.append({
                "timestamp": r.timestamp,
                "temp_avg": r.temp_avg + temp_correction,
                "temp_min": r.temp_min + temp_correction,
                "temp_max": r.temp_max + temp_correction,
                "humidity_avg": r.humidity_avg + humidity_correction,
                "humidity_min": r.humidity_min + humidity_correction,
                "humidity_max": r.humidity_max + humidity_correction,
                "sensor": {

                    "id": sensor.id,
                    "name" : sensor.name,
                    "temp_calibration" : sensor.temp_calibration,
                    "humidity_calibration" : sensor.humidity_calibration

                } if sensor else None
            })

        return results


@data_router.get("/daily")
def get_daily_readings():
    row_number = int(364)

    with SessionLocal() as db:
        readings = db.execute(
            select(DailyReading)
            .order_by(DailyReading.timestamp.desc())  # type: ignore
            .limit(int(row_number))
        ).scalars().all()
        results = []
        for r in readings:
            sensor = db.get(Sensor, r.sensor_id) if r.sensor_id else None
            temp_correction = sensor.temp_calibration if sensor and sensor.temp_calibration else 0.0
            humidity_correction = sensor.humidity_calibration if sensor and sensor.humidity_calibration else 0.0
            results.append({
                "timestamp": r.timestamp,
                "temp_avg": r.temp_avg + temp_correction,
                "temp_min": r.temp_min + temp_correction,
                "temp_max": r.temp_max + temp_correction,
                "humidity_avg": r.humidity_avg + humidity_correction,
                "humidity_min": r.humidity_min + humidity_correction,
                "humidity_max": r.humidity_max + humidity_correction,
                "sensor": {

                    "id": sensor.id,
                    "name" : sensor.name,
                    "temp_calibration" : sensor.temp_calibration,
                    "humidity_calibration" : sensor.humidity_calibration

                } if sensor else None
            })

        return results


@data_router.get("/granular")
def get_granular_readings():
    # get the last 14 days of data
    row_number = int(14 * 24 * (60 / 5))  # assuming 5 minute readings
    with SessionLocal() as db:
        readings = db.execute(
            select(SensorReading)
            .order_by(SensorReading.timestamp.desc())  # type: ignore
            .limit(int(row_number))
        ).scalars().all()
        result = []
        for r in readings:
            sensor = db.get(Sensor, r.sensor_id) if r.sensor_id else None
            temp_correction = sensor.temp_calibration if sensor and sensor.temp_calibration else 0.0
            humidity_correction = sensor.humidity_calibration if sensor and sensor.humidity_calibration else 0.0
            result.append({
                "id": r.id,
                "temp": r.temp + temp_correction,
                "humidity": r.humidity + humidity_correction,
                "timestamp": r.timestamp,
                "sensor_id": r.sensor_id,
                "sensor": sensor.name if sensor else None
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


@data_router.get("/consol")
def get_scaled_data(hours: int):
    granular_hours_to_retrieve = min(24, hours)
    remaining_hourly_hours_to_retrieve = hours - granular_hours_to_retrieve

    with SessionLocal() as db:
        full_granular_readings = db.execute(
            text(
                f"SELECT * "
                f"FROM sensorreading "
                f"WHERE timestamp >= datetime('now', '-{granular_hours_to_retrieve} hour') "
                f"ORDER BY timestamp DESC "
            )  # type: ignore
        )  # type: ignore

        hourly_readings = db.execute(
            text(
                f"SELECT temp_avg as temp, "
                f"humidity_avg as humidity, "
                f"timestamp, "
                f"sensor_id "
                f"FROM hourly_data "
                f"WHERE timestamp < datetime('now', '-{granular_hours_to_retrieve} hour') "
                f"AND timestamp >= datetime('now', '-{granular_hours_to_retrieve + remaining_hourly_hours_to_retrieve} hour') "
                f"ORDER BY timestamp desc"

            )  # type: ignore
        )

        results = []
        for reading in hourly_readings:
            sensor = db.get(Sensor, reading.sensor_id) if reading.sensor_id else None
            temp_correction = sensor.temp_calibration if sensor and sensor.temp_calibration else 0.0
            humidity_correction = sensor.humidity_calibration if sensor and sensor.humidity_calibration else 0.0
            results.append({
                "temp": reading.temp + temp_correction,
                "humidity": reading.humidity + humidity_correction,
                "timestamp": reading.timestamp,
                "sensor_id": reading.sensor_id,
                "sensor": {

                    "id": sensor.id,
                    "name" : sensor.name,
                    "temp_calibration" : sensor.temp_calibration,
                    "humidity_calibration" : sensor.humidity_calibration

                } if sensor else None
            })

        for reading in full_granular_readings:
            sensor = db.get(Sensor, reading.sensor_id) if reading.sensor_id else None
            temp_correction = sensor.temp_calibration if sensor and sensor.temp_calibration else 0.0
            humidity_correction = sensor.humidity_calibration if sensor and sensor.humidity_calibration else 0.0
            results.append({
                "temp": reading.temp + temp_correction,
                "humidity": reading.humidity + humidity_correction,
                "timestamp": reading.timestamp,
                "sensor_id": reading.sensor_id,
                "sensor": {

                        "id": sensor.id,
                        "name" : sensor.name,
                        "temp_calibration" : sensor.temp_calibration,
                        "humidity_calibration" : sensor.humidity_calibration

                } if sensor else None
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
                    f"SELECT temp, humidity, timestamp FROM sensorreading "
                    f"WHERE temp = (SELECT {func}(temp) FROM sensorreading) "
                    f"ORDER BY timestamp DESC LIMIT 1")  # type: ignore
            ).first()  # type: ignore
            if not result:
                return {}
            return {"temp": result[0], "humidity": result[1], "timestamp": result[2]}
        else:
            result = db.execute(text(
                f"SELECT temp, humidity, timestamp FROM sensorreading "
                f"WHERE humidity = (SELECT {func}(humidity) FROM sensorreading) "
                f"ORDER BY timestamp DESC LIMIT 1")  # type: ignore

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
            f"SELECT temp, timestamp FROM sensorreading ORDER BY temp DESC LIMIT 1")  # type: ignore
        ).first()  # type: ignore
        low_temp_record = db.execute(text(
            f"SELECT temp, timestamp FROM sensorreading ORDER BY temp ASC LIMIT 1")  # type: ignore
        ).first()  # type: ignore
        high_humidity_record = db.execute(text(
            f"SELECT humidity, timestamp FROM sensorreading ORDER BY humidity DESC LIMIT 1")  # type: ignore
        ).first()  # type: ignore
        low_humidity_record = db.execute(text(
            f"SELECT humidity, timestamp FROM sensorreading ORDER BY humidity ASC LIMIT 1")  # type: ignore
        ).first()  # type: ignore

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


@data_router.get("/sensors")
def get_sensors():
    with SessionLocal() as db:
        results = db.scalars(select(Sensor)).all()
        return [
            {
                "id": res.id,
                "name" : res.name,
                "temp_calibration" : res.temp_calibration,
                "humidity_calibration" : res.humidity_calibration
            }
            for res in results
        ]

