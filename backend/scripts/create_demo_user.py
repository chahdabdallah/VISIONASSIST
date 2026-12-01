"""Create a local demo user and session. Never use in production."""

import os
import uuid
from getpass import getpass

from dotenv import dotenv_values
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.core.security import hash_password
from backend.app.models.identity import Session, User, room_name_for_session
from database.session import get_engine


def main() -> None:
    app_env = os.getenv("APP_ENV") or dotenv_values(".env").get("APP_ENV")

    if app_env != "development":
        raise SystemExit(
            "This helper only runs when APP_ENV is explicitly set to development."
        )

    email = input("Demo email: ").strip().lower()
    if "@" not in email or len(email) > 320:
        raise SystemExit("Enter a valid demo email.")

    password = getpass("Demo password: ")
    confirmation = getpass("Confirm demo password: ")

    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    if len(password) < 12:
        raise SystemExit("Use a password with at least 12 characters.")

    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)

    with factory() as db:
        if db.scalar(select(User).where(User.email == email)):
            raise SystemExit("A user with this email already exists.")

        user_id = uuid.uuid4()
        session_id = uuid.uuid4()
        room_name = room_name_for_session(session_id)

        try:
            db.add(
                User(
                    id=user_id,
                    email=email,
                    password_hash=hash_password(password),
                )
            )
            db.flush()

            db.add(
                Session(
                    id=session_id,
                    user_id=user_id,
                    status="created",
                    room_name=room_name,
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            raise

    print("Demo user and session created.")
    print("User ID:", user_id)
    print("Session ID:", session_id)
    print("Room name:", room_name)


if __name__ == "__main__":
    main()
