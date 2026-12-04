from datetime import time

from fastapi import APIRouter, Depends, Path, HTTPException
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlmodel import Session, col

from api.auth import get_db
from models.models import SleepSchedule

schedule_router = APIRouter(prefix="/api/schedule")


class NightIn(BaseModel):
    sleep: time | None = None
    wake: time | None = None

    @model_validator(mode="after")
    def both_or_neither(self):
        if (self.sleep is None) != (self.wake is None):
            raise ValueError("set both sleep and wake, or neither to skip the night")
        return self


def to_dict(row: SleepSchedule) -> dict:
    return {"weekday": row.weekday, "sleep": row.sleep, "wake": row.wake}


@schedule_router.get("")
def get_schedule(db: Session = Depends(get_db)):
    return [to_dict(row) for row in db.scalars(select(SleepSchedule).order_by(col(SleepSchedule.weekday)))]


@schedule_router.put("/{weekday}")
def set_night(night: NightIn, weekday: int = Path(ge=0, le=6), db: Session = Depends(get_db)):
    row = db.get(SleepSchedule, weekday)
    if row is None:
        row = SleepSchedule(weekday=weekday)
        db.add(row)
    row.sleep, row.wake = night.sleep, night.wake
    db.commit()
    return to_dict(row)
