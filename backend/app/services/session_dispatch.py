"""Database-authorized dispatch to the private worker coordinator."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from backend.app.core.config import get_settings
from backend.app.models.identity import Session
from backend.app.services.worker_coordinator import WorkerCoordinatorError
from backend.app.services.worker_protocol import WorkerStartCommand


class SessionDispatchDenied(RuntimeError):
    pass


def start_session_worker(
    db: DBSession,
    session_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    coordinator,
    issue,
):
    """Caller commits or rolls back; row lock remains held during dispatch."""
    session = db.scalar(
        select(Session)
        .where(
            Session.id == session_id,
            Session.user_id == user_id,
        )
        .with_for_update()
    )

    if session is None:
        raise SessionDispatchDenied("Session not found.")

    if (
        session.status not in {"created", "active"}
        or session.stop_requested_at is not None
    ):
        raise SessionDispatchDenied("Session cannot start a worker.")

    credential = issue(session.id, "vision")
    command = WorkerStartCommand(
        session_id=session.id,
        room_name=session.room_name,
        participant_identity=credential.participant_identity,
        livekit_url=get_settings().livekit_url,
        access_token=credential.access_token,
        expires_at=credential.expires_at,
    )
    reply = coordinator.start(command)

    if (
        reply.session_id != session.id
        or reply.state not in {"starting", "ready", "processing"}
    ):
        raise WorkerCoordinatorError("Worker startup was not confirmed.")

    # Worker readiness does not prove a usable camera publication.
    # Canonical activation remains the runtime observer's responsibility.
    return reply


def ensure_session_worker(
    db: DBSession,
    session_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    coordinator,
    issue,
):
    """Restore a missing worker before an existing camera session resumes."""
    session = db.scalar(
        select(Session)
        .where(Session.id == session_id, Session.user_id == user_id)
        .with_for_update()
    )
    if session is None:
        raise SessionDispatchDenied("Session not found.")
    if (
        session.status not in {"created", "active"}
        or session.stop_requested_at is not None
    ):
        raise SessionDispatchDenied("Session cannot start a worker.")

    credential = issue(session.id, "vision")
    command = WorkerStartCommand(
        session_id=session.id,
        room_name=session.room_name,
        participant_identity=credential.participant_identity,
        livekit_url=get_settings().livekit_url,
        access_token=credential.access_token,
        expires_at=credential.expires_at,
    )
    reply = coordinator.ensure(command)
    if reply.state not in {"starting", "ready", "processing", "degraded"}:
        raise WorkerCoordinatorError("Worker recovery was not confirmed.")
    return reply
