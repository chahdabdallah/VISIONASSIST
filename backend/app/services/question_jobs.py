"""Transactional question-job leases and ordered state transitions.

Callers commit successful operations. No model processing runs here.
"""

from datetime import timedelta

from sqlalchemy import select

from backend.app.models.identity import Session
from backend.app.models.questions import Answer, Question
from database.base import utc_now


class QuestionJobError(ValueError):
    pass


NEXT_STATE = {
    "transcribing": "retrieving",
    "retrieving": "generating",
    "generating": "synthesizing",
    "synthesizing": "completed",
}


def claim_question(db, question_id, worker_id, *, lease_seconds=30):
    if not 1 <= lease_seconds <= 120:
        raise QuestionJobError("Invalid lease duration.")
    if worker_id is None:
        raise QuestionJobError("Worker identity is required.")

    # Session-first locking matches stop/upload coordination.
    session_id = db.scalar(
        select(Question.session_id).where(Question.id == question_id)
    )
    if session_id is None:
        return None

    session = db.scalar(
        select(Session).where(Session.id == session_id).with_for_update()
    )
    question = db.scalar(
        select(Question)
        .where(Question.id == question_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if question is None or session is None:
        return None

    now = utc_now()
    if (
        session.status != "active"
        or session.stop_requested_at is not None
        or question.status != "queued"
        or question.lease_owner is not None
        or question.available_at > now
        or question.deadline_at <= now
        or question.input_expires_at <= now
        or question.input_deleted_at is not None
        or question.input_audio_key is None
    ):
        return None

    question.status = "transcribing"
    question.state_changed_at = now
    question.attempt_count += 1
    question.lease_owner = worker_id
    question.lease_expires_at = min(
        now + timedelta(seconds=lease_seconds),
        question.deadline_at,
        question.input_expires_at,
    )
    db.flush()
    return question


def leased_question(db, question_id, worker_id):
    session_id = db.scalar(
        select(Question.session_id).where(Question.id == question_id)
    )
    if session_id is None:
        raise QuestionJobError("Question is unavailable.")

    session = db.scalar(
        select(Session).where(Session.id == session_id).with_for_update()
    )
    question = db.scalar(
        select(Question)
        .where(Question.id == question_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = utc_now()
    if (
        question is None
        or session is None
        or session.status != "active"
        or session.stop_requested_at is not None
        or worker_id is None
        or question.lease_owner != worker_id
        or question.lease_expires_at is None
        or question.lease_expires_at <= now
        or question.deadline_at <= now
        or (
            question.status in {"queued", "transcribing"}
            and question.input_expires_at <= now
        )
        or question.status not in NEXT_STATE
    ):
        raise QuestionJobError("Question lease is unavailable.")
    return question


def renew_question_lease(
    db, question_id, worker_id, *, lease_seconds=30,
):
    if not 1 <= lease_seconds <= 120:
        raise QuestionJobError("Invalid lease duration.")
    question = leased_question(db, question_id, worker_id)
    question.lease_expires_at = min(
        utc_now() + timedelta(seconds=lease_seconds),
        question.deadline_at,
    )
    db.flush()
    return question


def advance_question(db, question_id, worker_id, target):
    question = leased_question(db, question_id, worker_id)
    if NEXT_STATE.get(question.status) != target:
        raise QuestionJobError("Invalid question state transition.")

    if target == "retrieving" and not (
        question.transcript and question.transcript.strip()
    ):
        raise QuestionJobError("A real transcript is required.")

    if target == "completed":
        answer = db.scalar(
            select(Answer).where(Answer.question_id == question.id)
        )
        if answer is None or not answer.answer_text.strip():
            raise QuestionJobError("A persisted answer is required.")

    now = utc_now()
    question.status = target
    question.state_changed_at = now
    if target == "completed":
        question.completed_at = now
        question.lease_owner = None
        question.lease_expires_at = None
    db.flush()
    return question
