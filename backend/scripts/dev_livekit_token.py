"""Development-only LiveKit token helper. Do not use in production."""

import argparse
import os
import uuid
from datetime import timedelta

from dotenv import dotenv_values
from livekit import api
from sqlalchemy.orm import sessionmaker

from backend.app.models.identity import Session, room_name_for_session
from database.session import get_engine


def local_setting(name: str) -> str | None:
    return os.getenv(name) or dotenv_values(".env").get(name)


def make_token(
    session_id: uuid.UUID,
    role: str,
    api_key: str,
    api_secret: str,
) -> str:
    if role not in {"camera", "vision"}:
        raise ValueError("Role must be camera or vision.")

    room = room_name_for_session(session_id)
    is_camera = role == "camera"

    grants = api.VideoGrants(
        room_join=True,
        room=room,
        can_publish=is_camera,
        can_publish_sources=["camera"] if is_camera else None,
        can_subscribe=not is_camera,
        can_publish_data=False,
    )

    return (
        api.AccessToken(api_key, api_secret)
        .with_identity(f"{role}_{session_id}")
        .with_grants(grants)
        .with_ttl(timedelta(minutes=15))
        .to_jwt()
    )


def main() -> None:
    if local_setting("APP_ENV") != "development":
        raise SystemExit(
            "This helper only runs when APP_ENV is explicitly set to development."
        )

    parser = argparse.ArgumentParser(description="Issue one temporary dev token.")
    parser.add_argument("session_id", type=uuid.UUID)
    parser.add_argument("role", choices=["camera", "vision"])
    args = parser.parse_args()

    api_key = local_setting("LIVEKIT_API_KEY")
    api_secret = local_setting("LIVEKIT_API_SECRET")

    if not api_key or not api_secret:
        raise SystemExit("LiveKit API key and secret are required.")

    factory = sessionmaker(bind=get_engine())

    with factory() as db:
        session = db.get(Session, args.session_id)
        if session is None or session.status not in {"created", "active"}:
            raise SystemExit("An existing created or active session is required.")
        if session.room_name != room_name_for_session(args.session_id):
            raise SystemExit("Session room name does not match its UUID.")

    token = make_token(args.session_id, args.role, api_key, api_secret)

    print("Temporary development token; expires in 15 minutes.")
    print("Share only with the authorized teammate through a trusted channel.")
    print(token)


if __name__ == "__main__":
    main()
