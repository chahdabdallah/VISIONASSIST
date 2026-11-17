"""Close phone sessions that were abandoned long ago (app closed without Stop).

Runs once when the backend starts. A session is closed only when ALL hold:
  * it is still marked "created" or "active" and no stop was ever requested;
  * the session row has not changed for ``idle_hours`` (default 6);
  * no frame was captured and no question was asked in that period.
A session in use is therefore never touched. Nothing is deleted: the row is
only marked "stopped", exactly as if the user had pressed Stop. Its frames,
questions and answers stay in the database.
"""

import logging
import os
from datetime import timedelta

from sqlalchemy import exists, select, text, update

from backend.app.models.identity import Session
from backend.app.models.questions import Question
from database.base import utc_now

logger = logging.getLogger(__name__)

DEFAULT_IDLE_HOURS = 6.0


def idle_hours_setting():
    """VISIONASSIST_ABANDONED_SESSION_HOURS; 0 turns the cleanup off."""
    raw = os.environ.get("VISIONASSIST_ABANDONED_SESSION_HOURS", "").strip()
    try:
        value = float(raw) if raw else DEFAULT_IDLE_HOURS
    except ValueError:
        return DEFAULT_IDLE_HOURS
    return value if value >= 0 else DEFAULT_IDLE_HOURS


def finalize_abandoned_sessions(db, *, idle_hours=DEFAULT_IDLE_HOURS, now=None):
    """Mark long-abandoned sessions stopped. Returns how many were closed."""
    if not idle_hours or idle_hours <= 0:
        return 0
    from vision.storage.orm_models import VisualFrame

    now = now or utc_now()
    cutoff = now - timedelta(hours=float(idle_hours))
    recent_frame = exists().where(
        VisualFrame.session_id == Session.id,
        VisualFrame.captured_at >= cutoff,
    )
    recent_question = exists().where(
        Question.session_id == Session.id,
        Question.created_at >= cutoff,
    )
    # Never wait on a row someone is using; never run long at startup.
    db.execute(text("SET LOCAL lock_timeout = '1000ms'"))
    db.execute(text("SET LOCAL statement_timeout = '5000ms'"))
    ids = db.scalars(
        select(Session.id)
        .where(
            Session.status.in_(("created", "active")),
            Session.stop_requested_at.is_(None),
            Session.created_at < cutoff,
            Session.updated_at < cutoff,
            ~recent_frame,
            ~recent_question,
        )
        .with_for_update(skip_locked=True)
    ).all()
    if ids:
        db.execute(
            update(Session)
            .where(Session.id.in_(ids))
            .values(status="stopped", stop_requested_at=now)
            .execution_options(synchronize_session=False)
        )
    db.commit()
    return len(ids)


def close_abandoned_sessions_at_startup():
    """Best effort: any failure is logged and never stops the backend."""
    try:
        hours = idle_hours_setting()
        if hours <= 0:
            return 0
        from sqlalchemy.orm import sessionmaker
        from database.session import get_engine

        factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
        with factory() as db:
            closed = finalize_abandoned_sessions(db, idle_hours=hours)
        if closed:
            logger.info(
                "Closed %d abandoned phone session(s) idle for over %.0f hours.",
                closed, hours,
            )
        return closed
    except Exception as error:
        logger.warning(
            "Abandoned-session cleanup skipped (%s).", type(error).__name__,
        )
        return 0
