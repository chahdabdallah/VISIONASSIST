"""Sprint 1 session-creation and stop-request endpoints.

The worker coordinator is not wired yet: STOPPING is intentional, not STOPPED.
No synthetic stream/AI health claims are returned.
"""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from livekit import api
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from backend.app.api.auth import current_user
from backend.app.api.viewer_tokens import LiveKitCredentials, livekit_credential
from backend.app.core.config import get_settings
from backend.app.services.worker_coordinator import coordinator
from backend.app.models.identity import Session, User, room_name_for_session
from database.session import get_session

router = APIRouter()
CAMERA_TOKEN_TTL = timedelta(minutes=15)


class CreateSessionRequest(BaseModel):
    language: str = "en"


class CreateSessionResponse(BaseModel):
    session_id: uuid.UUID
    status: str
    language: str
    created_at: datetime
    livekit: LiveKitCredentials


class StopSessionResponse(BaseModel):
    session_id: uuid.UUID
    status: str
    requested_at: datetime


class ComponentStatus(BaseModel):
    state: str = "unavailable"


class StreamStatus(ComponentStatus):
    camera_publishing: bool | None = None


class SessionStatusResponse(BaseModel):
    session_id: uuid.UUID
    status: str
    stream: StreamStatus
    vision_worker: ComponentStatus
    ai_service: ComponentStatus


def owned_session(db: DBSession, session_id: uuid.UUID, user_id: uuid.UUID) -> Session:
    found = db.scalar(select(Session).where(Session.id == session_id, Session.user_id == user_id))
    if found is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return found


def signing_credentials() -> tuple[str, str]:
    key = livekit_credential("LIVEKIT_API_KEY")
    secret = livekit_credential("LIVEKIT_API_SECRET")
    if not key or not secret:
        raise HTTPException(status_code=503, detail="LiveKit credentials unavailable")
    return key, secret


@router.post("/sessions", response_model=CreateSessionResponse, status_code=201, tags=["Sessions"])
def create_session(
    payload: CreateSessionRequest,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    if payload.language not in ("en", "fr"):
        raise HTTPException(status_code=422, detail="language must be en or fr")
    key, secret = signing_credentials()
    session_id = uuid.uuid4()
    room = room_name_for_session(session_id)
    identity = f"camera_{session_id}"
    grant = api.VideoGrants(
        room_join=True,
        room=room,
        can_publish=True,
        can_publish_sources=["camera"],
        can_subscribe=False,
        can_publish_data=False,
    )
    token = (
        api.AccessToken(key, secret)
        .with_identity(identity)
        .with_grants(grant)
        .with_ttl(CAMERA_TOKEN_TTL)
        .to_jwt()
    )
    record = Session(id=session_id, user_id=user.id, room_name=room, status="created")
    db.add(record)
    db.flush()
    # Transaction behavior follows the existing SQLAlchemy session fixture.
    db.commit()
    db.refresh(record)
    return CreateSessionResponse(
        session_id=record.id,
        status=record.status,
        language=payload.language,
        created_at=record.created_at,
        livekit=LiveKitCredentials(
            url=get_settings().livekit_url,
            room_name=room,
            participant_identity=identity,
            access_token=token,
        ),
    )


@router.post("/sessions/{session_id}/stop", response_model=StopSessionResponse, tags=["Sessions"])
def request_stop(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    record = owned_session(db, session_id, user.id)
    if record.status == "stopped":
        return StopSessionResponse(session_id=record.id, status=record.status, requested_at=datetime.now(timezone.utc))
    if record.status not in ("created", "active", "stopping"):
        raise HTTPException(status_code=409, detail="Session cannot be stopped")
    record.status = "stopping"
    db.commit()
    try:
        stopped_locally = coordinator.stop(session_id)
    except (RuntimeError, TimeoutError):
        raise HTTPException(status_code=503, detail="Worker shutdown unconfirmed") from None
    # Only declare stopped if a local worker completed shutdown, or if this
    # session never had a worker. An unknown active worker is NOT confirmed off.
    if stopped_locally:
        record.status = "stopped"
        db.commit()
    return StopSessionResponse(session_id=record.id, status=record.status, requested_at=datetime.now(timezone.utc))


@router.get("/sessions/{session_id}/status", response_model=SessionStatusResponse, tags=["Sessions"])
def get_session_status(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    record = owned_session(db, session_id, user.id)
    # No worker/LiveKit telemetry bridge yet. Never fabricate connected/processing.
    worker = coordinator.health(session_id)
    return SessionStatusResponse(
        session_id=record.id,
        status=record.status,
        stream=StreamStatus(state="unavailable", camera_publishing=None),
        vision_worker=ComponentStatus(state=worker["state"] if worker else "unavailable"),
        ai_service=ComponentStatus(state="unavailable"),
    )
