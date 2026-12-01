"""Owner-authorized, room-scoped LiveKit viewing credentials.

Requires the established backend login. Never returns the LiveKit signing secret.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, HTTPException
from livekit import api
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from backend.app.api.auth import current_user
from backend.app.core.config import get_settings
from backend.app.models.identity import Session, User, room_name_for_session
from database.session import get_session

router = APIRouter()
TOKEN_LIFETIME = timedelta(minutes=15)


class LiveKitCredentials(BaseModel):
    url: str
    room_name: str
    participant_identity: str
    access_token: str


class ViewerTokenResponse(BaseModel):
    livekit: LiveKitCredentials
    expires_at: datetime


def livekit_credential(name: str) -> str | None:
    # Secrets stay on the backend. .env fallback matches existing development helper.
    return os.getenv(name) or dotenv_values(".env").get(name)


@router.post(
    "/sessions/{session_id}/viewer-token",
    response_model=ViewerTokenResponse,
    tags=["Sessions"],
)
def create_viewer_token(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    # Filter by BOTH session ID and owner; 404 avoids leaking others' sessions.
    session = db.scalar(
        select(Session).where(Session.id == session_id, Session.user_id == user.id)
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.status not in {"created", "active"}:
        raise HTTPException(status_code=409, detail="Session is not viewable")
    if session.room_name != room_name_for_session(session.id):
        raise HTTPException(status_code=409, detail="Invalid session room")

    api_key = livekit_credential("LIVEKIT_API_KEY")
    api_secret = livekit_credential("LIVEKIT_API_SECRET")
    if not api_key or not api_secret:
        raise HTTPException(status_code=503, detail="LiveKit credentials unavailable")

    identity = f"dashboard_{session_id}_{uuid.uuid4().hex[:12]}"
    grants = api.VideoGrants(
        room_join=True,
        room=session.room_name,
        can_publish=False,
        can_subscribe=True,
        can_publish_data=False,
    )
    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_grants(grants)
        .with_ttl(TOKEN_LIFETIME)
        .to_jwt()
    )
    return ViewerTokenResponse(
        livekit=LiveKitCredentials(
            url=get_settings().livekit_url,
            room_name=session.room_name,
            participant_identity=identity,
            access_token=token,
        ),
        expires_at=datetime.now(timezone.utc) + TOKEN_LIFETIME,
    )
