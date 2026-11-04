"""Persist independently confirmed worker and room cleanup."""

import logging

from sqlalchemy import select, text

from backend.app.models.identity import Session
from database.base import utc_now


logger = logging.getLogger(__name__)


def complete_session_cleanup(
    db, session_id, user_id, *, coordinator, room_admin,
):
    def load_locked():
        db.execute(text("SET LOCAL lock_timeout = '1000ms'"))
        db.execute(text("SET LOCAL statement_timeout = '5000ms'"))
        return db.scalar(
            select(Session)
            .where(Session.id == session_id, Session.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    session = load_locked()
    if (
        session is None
        or session.status != "stopping"
        or session.stop_requested_at is None
    ):
        db.commit()
        return

    if (
        session.worker_cleanup_confirmed_at is None
        and coordinator is not None
    ):
        try:
            reply = coordinator.stop(session_id)
            if (
                reply is not None
                and reply.session_id == session_id
                and reply.state == "stopped"
                and reply.cleanup_complete
            ):
                session.worker_cleanup_confirmed_at = utc_now()
        except Exception:
            logger.warning(
                "session_worker_stop_failed",
                extra={"session_id": str(session_id)},
            )

    # Save worker acknowledgment before attempting room deletion.
    db.commit()

    session = load_locked()
    if (
        session is None
        or session.status != "stopping"
        or session.stop_requested_at is None
    ):
        db.commit()
        return

    if session.room_cleanup_confirmed_at is None and room_admin is not None:
        try:
            room_admin.delete_room(session_id, session.room_name)
            session.room_cleanup_confirmed_at = utc_now()
        except Exception:
            logger.warning(
                "session_room_stop_failed",
                extra={"session_id": str(session_id)},
            )

    if (
        session.worker_cleanup_confirmed_at is not None
        and session.room_cleanup_confirmed_at is not None
    ):
        session.status = "stopped"

    db.commit()
