"""Reconcile interrupted jobs without fabricating processing results."""

from sqlalchemy import select

from backend.app.models.identity import Session
from backend.app.models.questions import Question
from database.base import utc_now


TERMINAL_STATES = {"completed", "failed", "canceled"}


def reconcile_question(db, question_id):
    """Lock and reconcile one job; caller commits the transaction."""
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
    if question is None or question.status in TERMINAL_STATES:
        return question

    now = utc_now()
    failure = None

    if (
        session is None
        or session.status != "active"
        or session.stop_requested_at is not None
    ):
        question.status = "canceled"
        failure = ("SESSION_ENDED", "The session is no longer active.")
    elif question.deadline_at <= now:
        question.status = "failed"
        failure = ("QUESTION_TIMEOUT", "Question processing exceeded its deadline.")
    elif question.status in {"queued", "transcribing"} and (
        question.input_expires_at <= now
        or question.input_deleted_at is not None
        or question.input_audio_key is None
    ):
        question.status = "failed"
        failure = ("INPUT_EXPIRED", "The question audio is no longer available.")
    # A completed speech worker intentionally releases the lease before the
    # retrieval worker claims its persisted handoff.  It is not an interrupted
    # job and must remain eligible for exactly one retrieval claim.
    elif (
        question.status == "retrieving"
        and (question.retrieval_metadata or {}).get("handoff") == "pending"
        and question.lease_owner is None
        and question.lease_expires_at is None
    ):
        pass
    elif question.status != "queued" and (
        question.lease_owner is None
        or question.lease_expires_at is None
        or question.lease_expires_at <= now
    ):
        question.status = "failed"
        failure = (
            "PROCESSING_INTERRUPTED",
            "Question processing was interrupted. Submit a new recording.",
        )

    if failure is not None:
        question.last_error_code, question.last_error_message = failure
        question.state_changed_at = now
        question.lease_owner = None
        question.lease_expires_at = None

    db.flush()
    return question
