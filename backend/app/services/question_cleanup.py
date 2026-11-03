"""Retryable deletion of expired or terminal private question audio."""

from sqlalchemy import select

from backend.app.models.questions import Answer
from backend.app.services.question_recovery import (
    TERMINAL_STATES,
    reconcile_question,
)
from database.base import utc_now


def cleanup_question_audio(db, question_id, store):
    """Caller commits; missing files count as already deleted.

    A failed deletion leaves its database marker unset so a later run retries.
    """
    question = reconcile_question(db, question_id)
    if question is None:
        return None

    now = utc_now()
    if (
        question.input_audio_key is not None
        and question.input_deleted_at is None
        and (
            question.status in TERMINAL_STATES
            or question.input_expires_at <= now
        )
    ):
        store.delete(question.input_audio_key)
        question.input_deleted_at = now

    answer = db.scalar(
        select(Answer)
        .where(Answer.question_id == question.id)
        .with_for_update()
    )
    if (
        answer is not None
        and answer.audio_key is not None
        and answer.audio_deleted_at is None
        and (
            question.status in {"failed", "canceled"}
            or answer.audio_expires_at is None
            or answer.audio_expires_at <= now
        )
    ):
        store.delete(answer.audio_key)
        answer.audio_deleted_at = now

    db.flush()
    return question
