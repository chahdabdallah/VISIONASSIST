"""Server-only LiveKit credentials. Never log issued tokens or signing keys."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt

from backend.app.models.identity import room_name_for_session


@dataclass(frozen=True)
class RoomCredential:
    room_name: str
    participant_identity: str
    expires_at: datetime
    access_token: str = field(repr=False)


def issue_room_credential(
    session_id: uuid.UUID,
    role: Literal["camera", "dashboard", "vision"],
    *,
    api_key: str,
    api_secret: str,
    ttl_seconds: int = 300,
) -> RoomCredential:
    """Caller must authorize ownership and session state before issuance."""
    if not isinstance(session_id, uuid.UUID):
        raise ValueError("A UUID session identifier is required.")
    if role not in {"camera", "dashboard", "vision"}:
        raise ValueError("Unsupported participant role.")
    if not api_key or not api_secret:
        raise ValueError("LiveKit signing credentials are required.")
    if not 60 <= ttl_seconds <= 900:
        raise ValueError("Token TTL must be between 60 and 900 seconds.")

    # Import only when issuing a token, not when importing the public API.
    from livekit import api

    room = room_name_for_session(session_id)
    identity = f"{role}_{session_id}"
    if role == "dashboard":
        identity += f"_{uuid.uuid4().hex}"

    # Helper voice call: the phone (camera) and the dashboard may publish a
    # microphone and exchange small call messages (data), e.g. "a question is
    # being recorded" or "the helper is talking". The vision worker stays a
    # video-only listener that never publishes anything.
    camera = role == "camera"
    dashboard = role == "dashboard"
    if camera:
        sources = ["camera", "microphone"]
    elif dashboard:
        sources = ["microphone"]
    else:
        sources = None
    grants = api.VideoGrants(
        room_join=True,
        room=room,
        can_publish=camera or dashboard,
        can_publish_sources=sources,
        can_subscribe=True,
        can_publish_data=camera or dashboard,
        can_update_own_metadata=False,
    )

    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_grants(grants)
        .with_ttl(timedelta(seconds=ttl_seconds))
        .to_jwt()
    )

    # Read the actual signed expiry instead of estimating it separately.
    claims = jwt.decode(
        token,
        api_secret,
        algorithms=["HS256"],
        issuer=api_key,
        options={"require": ["exp", "sub", "iss"]},
    )

    return RoomCredential(
        room_name=room,
        participant_identity=identity,
        expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc),
        access_token=token,
    )
