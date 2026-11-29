from argon2 import PasswordHasher
import getpass
from sqlalchemy import insert, select

from models.models import User
from database import engine
from sqlmodel import Session, col


def get_username() -> str:
    username = input("Username\n")
    if not username:
        print("Username can't be blank")
        return get_username()

    with Session(engine) as db:
        matchers = db.scalars(select(User).where(col(User.username) == username)).all()
        if len(matchers) > 0:
            print(f"Username '{username}' already exists")
            return get_username()

    return username


def get_pass() -> str:
    password = getpass.getpass("Enter a password: ")
    if not password:
        print("Password cannot be empty")
        return get_pass()

    confirm_password = getpass.getpass("Confirm password : ")
    if password != confirm_password:
        print("Passwords don't match")
        return get_pass()

    ph = PasswordHasher()
    return ph.hash(password)


if __name__ == "__main__":
    _user_name = get_username()
    _hashed_pw = get_pass()

    statement = insert(User).values(
        username=_user_name,
        hashed_password=_hashed_pw,
        is_active=True,
        role="admin"
    )

    with Session(engine) as session:
        session.exec(statement)
        session.commit()

    print(f"User '{_user_name}' created")
