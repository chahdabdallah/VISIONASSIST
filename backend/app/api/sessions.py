"""Authenticated session creation and scoped viewer credentials."""

import uuid
import logging
from datetime import datetime, timezone
from typing import Callable, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from backend.app.api.auth import current_user
from backend.app.core.config import get_settings
from backend.app.models.identity import Session, User, room_name_for_session
from backend.app.services.livekit_tokens import RoomCredential, issue_room_credential
from database.base import utc_now
from database.session import get_session

from backend.app.services.session_credentials import (
    SessionCredentialDenied,
    SessionCredentialNotFound,
    issue_owned_participant_credential,
)

from backend.app.services.session_cleanup import complete_session_cleanup
from backend.app.services.livekit_admin import get_room_admin
from backend.app.services.worker_coordinator import get_worker_coordinator
from backend.app.services.session_dispatch import (
    SessionDispatchDenied,
    ensure_session_worker,
    start_session_worker,
)



router = APIRouter(tags=["Sessions"])
TokenIssuer = Callable[[uuid.UUID, str], RoomCredential]


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["en", "fr"]


class LiveKitConnection(BaseModel):
    url: str
    room_name: str
    participant_identity: str
    access_token: str = Field(repr=False)


class CreatedSessionResponse(BaseModel):
    session_id: uuid.UUID
    status: Literal["created"]
    language: Literal["en", "fr"]
    created_at: datetime
    livekit: LiveKitConnection


class ViewerTokenResponse(BaseModel):
    livekit: LiveKitConnection
    expires_at: datetime


class CameraTokenResponse(BaseModel):
    """Fresh, owner-scoped publisher credential for resuming a camera session."""

    session_id: uuid.UUID
    livekit: LiveKitConnection
    expires_at: datetime


def get_token_issuer() -> TokenIssuer:
    settings = get_settings()
    key = settings.livekit_api_key
    secret = settings.livekit_api_secret

    if (
        key is None or secret is None
        or not key.get_secret_value().strip()
        or not secret.get_secret_value().strip()
    ):
        raise HTTPException(
            status_code=503,
            detail="LiveKit credentials are not configured.",
        )

    def issue(session_id: uuid.UUID, role: str) -> RoomCredential:
        return issue_room_credential(
            session_id,
            role,
            api_key=key.get_secret_value(),
            api_secret=secret.get_secret_value(),
            ttl_seconds=settings.livekit_token_ttl_seconds,
        )

    return issue


def connection_for(credential: RoomCredential) -> LiveKitConnection:
    return LiveKitConnection(
        url=get_settings().livekit_url,
        room_name=credential.room_name,
        participant_identity=credential.participant_identity,
        access_token=credential.access_token,
    )


@router.post(
    "/sessions",
    response_model=CreatedSessionResponse,
    status_code=201,
)
def create_session(
    payload: CreateSessionRequest,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    issue: TokenIssuer = Depends(get_token_issuer),
    coordinator=Depends(get_worker_coordinator),
):
    if coordinator is None:
        raise HTTPException(status_code=503, detail="Worker coordinator unavailable.")

    session_id = uuid.uuid4()
    now = utc_now()
    credential = issue(session_id, "camera")

    session = Session(
        id=session_id,
        user_id=user.id,
        language=payload.language,
        status="created",
        room_name=room_name_for_session(session_id),
        created_at=now,
        updated_at=now,
    )
    db.add(session)
    # Persist first so the worker can reference the session through its FK.
    db.commit()

    try:
        start_session_worker(
            db, session_id, user.id,
            coordinator=coordinator,
            issue=issue,
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        # Startup failure must not leave a known child running.
        try:
            coordinator.stop(session_id)
        except Exception:
            pass

        failed = db.scalar(
            select(Session).where(Session.id == session_id).with_for_update()
        )
        if failed is not None and failed.status == "created":
            failed.status = "failed"
        db.commit()

        if isinstance(exc, SessionDispatchDenied):
            raise HTTPException(status_code=409, detail="Session cannot start.") from None
        raise HTTPException(status_code=503, detail="Worker startup failed.") from None

    return CreatedSessionResponse(
        session_id=session_id,
        status="created",
        language=payload.language,
        created_at=now,
        livekit=connection_for(credential),
    )


@router.post(
    "/sessions/{session_id}/camera-token",
    response_model=CameraTokenResponse,
)
def camera_token(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    issue: TokenIssuer = Depends(get_token_issuer),
    coordinator=Depends(get_worker_coordinator),
):
    """Rotate an expiring camera credential without creating another session."""
    try:
        credential = issue_owned_participant_credential(
            db, session_id, user.id, role="camera", issue=issue,
        )
    except SessionCredentialNotFound:
        raise HTTPException(status_code=404, detail="Session not found") from None
    except SessionCredentialDenied:
        raise HTTPException(
            status_code=409,
            detail="Session does not permit new camera credentials.",
        ) from None

    response = CameraTokenResponse(
        session_id=session_id,
        livekit=connection_for(credential),
        expires_at=credential.expires_at,
    )
    if coordinator is None:
        raise HTTPException(status_code=503, detail="Worker coordinator unavailable.")
    try:
        ensure_session_worker(
            db, session_id, user.id,
            coordinator=coordinator, issue=issue,
        )
    except SessionDispatchDenied:
        raise HTTPException(
            status_code=409,
            detail="Session does not permit worker recovery.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Vision worker recovery failed.",
        ) from None
    db.commit()
    return response


@router.post(
    "/sessions/{session_id}/viewer-token",
    response_model=ViewerTokenResponse,
)
def viewer_token(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    issue: TokenIssuer = Depends(get_token_issuer),
):
    try:
        credential = issue_owned_participant_credential(
            db, session_id, user.id,
            role="dashboard",
            issue=issue,
        )
    except SessionCredentialNotFound:
        raise HTTPException(status_code=404, detail="Session not found") from None
    except SessionCredentialDenied:
        raise HTTPException(
            status_code=409,
            detail="Session does not permit new credentials.",
        ) from None

    response = ViewerTokenResponse(
        livekit=connection_for(credential),
        expires_at=credential.expires_at,
    )
    db.commit()
    return response

class StopSessionResponse(BaseModel):
    session_id: uuid.UUID
    status: Literal["stopping", "stopped"]
    requested_at: datetime


@router.post(
    "/sessions/{session_id}/stop",
    response_model=StopSessionResponse,
)
def stop_session(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    coordinator=Depends(get_worker_coordinator),
    room_admin=Depends(get_room_admin),
):
    session = db.scalar(
        select(Session)
        .where(Session.id == session_id, Session.user_id == user.id)
        .with_for_update()
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    # Preserve the original timestamp across repeated stop requests.
    if session.stop_requested_at is None:
        session.stop_requested_at = utc_now()

    # A stopped session must never be reopened by a repeated stop request.
    if session.status != "stopped":
        session.status = "stopping"

    response = StopSessionResponse(
        session_id=session.id,
        status=session.status,
        requested_at=session.stop_requested_at.astimezone(timezone.utc),
    )
    # Persist stop intent before external operations.
    db.commit()

    if response.status == "stopping":
        complete_session_cleanup(
            db, session_id, user.id,
            coordinator=coordinator,
            room_admin=room_admin,
        )

    return response


from backend.app.services.session_runtime import (
    AIStatus,
    RuntimeObservation,
    RuntimeObserver,
    StreamStatus,
    WorkerStatus,
    get_runtime_observer,
)


class SessionStatusResponse(BaseModel):
    session_id: uuid.UUID
    status: Literal["created", "active", "stopping", "stopped", "failed"]
    stream: StreamStatus
    vision_worker: WorkerStatus
    ai_service: AIStatus


@router.get(
    "/sessions/{session_id}/status",
    response_model=SessionStatusResponse,
)
def session_status(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    observer: RuntimeObserver = Depends(get_runtime_observer),
):
    session = db.scalar(
        select(Session)
        .where(Session.id == session_id, Session.user_id == user.id)
        .with_for_update()
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    try:
        observation = observer.observe(session.id, session.room_name)
        if (
            observation.session_id != session.id
            or observation.room_name != session.room_name
        ):
            raise ValueError("Observation scope mismatch")
    except Exception:
        # Failure to observe is unknown health, never successful activation.
        observation = RuntimeObservation(
            session_id=session.id,
            room_name=session.room_name,
        )

    if (
        session.status == "created"
        and observation.usable_camera_video
        and observation.stream.camera_publishing
        and observation.stream.state == "connected"
    ):
        session.status = "active"

    response = SessionStatusResponse(
        session_id=session.id,
        status=session.status,
        stream=observation.stream,
        vision_worker=observation.vision_worker,
        ai_service=observation.ai_service,
    )
    db.commit()
    return response
