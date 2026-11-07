"""Claim the next stage without replaying speech recognition."""

from datetime import timedelta
import uuid

from sqlalchemy import select

from backend.app.models.identity import Session
from backend.app.models.questions import Question
from database.base import utc_now


def claim_retrieval(db, question_id, worker_id):
    if not isinstance(worker_id, uuid.UUID):
        raise ValueError("Worker UUID required.")

    session_id = db.scalar(
        select(Question.session_id).where(Question.id == question_id)
    )
    if session_id is None:
        return None
    session = db.scalar(
        select(Session).where(Session.id == session_id).with_for_update()
    )
    question = db.scalar(
        select(Question).where(Question.id == question_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = utc_now()
    if (
        session is None or question is None
        or session.status != "active"
        or session.stop_requested_at is not None
        or question.status != "retrieving"
        or (question.retrieval_metadata or {}).get("handoff") != "pending"
        or question.lease_owner is not None
        or question.lease_expires_at is not None
        or question.deadline_at <= now
        or question.input_expires_at <= now
        or question.input_deleted_at is not None
        or not question.transcript
        or not question.transcript.strip()
    ):
        return None

    question.lease_owner = worker_id
    question.lease_expires_at = min(
        now + timedelta(seconds=90),
        question.deadline_at,
        question.input_expires_at,
    )
    question.retrieval_metadata = {"handoff": "claimed"}
    db.flush()
    return question
