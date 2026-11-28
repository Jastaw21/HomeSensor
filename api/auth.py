from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import engine
from sqlmodel import Session
from models.models import User

ph = PasswordHasher()
DUMMY_HASH = ph.hash('Im-A-Clever-Sod-Giving-A-Dummy-Password')  #


def get_db():
    with Session(engine) as db:
        yield db


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    uid = request.session.get("uid")
    user = db.get(User, uid) if uid is not None else None
    if user is None or user.is_active == 0:
        raise HTTPException(status_code=401, detail="Not Authenticated")
    return user


class LoginIn(BaseModel):
    user_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    user: User | None = db.scalar(select(User).where(User.username == body.user_name))
    hash_ = user.hashed_password if user else DUMMY_HASH

    try:
        ok = ph.verify(hash_, body.password)
    except (VerifyMismatchError, InvalidHashError):
        ok = False

    if not ok or user is None or user.is_active == 0:
        raise HTTPException(status_code=401, detail="Invalid login credentials")

    if ph.check_needs_rehash(user.hashed_password):
        user.hashed_password = ph.hash(body.password)
        db.commit()

    request.session.clear()
    request.session["uid"] = user.id
    return {"user_name": user.username}


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"user_name": user.username}
