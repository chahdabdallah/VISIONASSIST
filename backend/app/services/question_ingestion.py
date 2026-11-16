"""Persist validated audio questions without running or fabricating AI."""

import logging
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DBSession

from backend.app.models.identity import Session, User
from backend.app.models.questions import Question
from backend.app.services.audio_validation import AudioValidationError
from database.base import utc_now


logger = logging.getLogger(__name__)


def reject(code, message, status):
    raise AudioValidationError(code, message, status)


def ingest_question(
    db: DBSession,
    *,
    user_id,
    submission,
    validated,
    store,
    retention_seconds=900,
):
    # Serialize submissions for one owner, including concurrent client retries.
    owner = db.scalar(
        select(User).where(User.id == user_id).with_for_update()
    )
    if owner is None:
        reject("UNAUTHORIZED", "Authentication is required.", 401)

    session = db.scalar(
        select(Session).where(
            Session.id == submission.session_id,
            Session.user_id == user_id,
        ).with_for_update()
    )
    if session is None:
        reject("NOT_FOUND", "The requested resource was not found.", 404)

    existing = db.scalar(
        select(Question).where(
            Question.user_id == user_id,
            Question.session_id == session.id,
            Question.client_request_id == submission.client_request_id,
        )
    )
    if existing is not None:
        existing_request_language = (
            (existing.transcription_metadata or {}).get(
                "requested_language", existing.language,
            )
        )
        if (
            existing_request_language != submission.language
            or existing.input_sha256 != validated.sha256
        ):
            reject(
                "IDEMPOTENCY_CONFLICT",
                "This request ID was already used for different input.",
                409,
            )
        db.commit()
        return existing

    if session.status != "active" or session.stop_requested_at is not None:
        reject(
            "INACTIVE_SESSION",
            "An active session is required to submit a question.",
            409,
        )

    from backend.app.core.config import get_settings

    settings = get_settings()
    now = utc_now()
    recent_count = db.scalar(
        select(func.count()).select_from(Question).where(
            Question.user_id == user_id,
            Question.created_at >= now - timedelta(minutes=1),
        )
    )
    pending_count = db.scalar(
        select(func.count()).select_from(Question).where(
            Question.user_id == user_id,
            Question.status.notin_(["completed", "failed", "canceled"]),
        )
    )
    if (
        recent_count >= settings.question_rate_limit_per_minute
        or pending_count >= settings.question_max_pending_per_user
    ):
        reject(
            "QUESTION_RATE_LIMIT",
            "Too many questions. Wait before submitting another recording.",
            429,
        )

    question = Question(
        id=uuid.uuid4(),
        user_id=user_id,
        session_id=session.id,
        client_request_id=submission.client_request_id,
        # The database contract stores the detected/selected supported
        # language. Auto-detect starts as English until Whisper resolves it.
        language=(submission.language if submission.language != "auto" else "en"),
        transcription_metadata=(
            {"requested_language": "auto"}
            if submission.language == "auto" else None
        ),
        status="queued",
        state_changed_at=now,
        input_sha256=validated.sha256,
        input_byte_count=validated.byte_count,
        input_duration_ms=validated.duration_ms,
        input_sample_rate=validated.sample_rate,
        input_expires_at=now + timedelta(seconds=retention_seconds),
        available_at=now,
        # Keep the durable job alive beyond the short-lived uploaded WAV.
        # Audio expiry protects private input; it must not cancel work after
        # the speech worker has persisted a transcript.
        deadline_at=now + timedelta(
            seconds=settings.question_processing_deadline_seconds
        ),
    )

    try:
        key = store.save(validated.wav_bytes)
    except OSError:
        reject(
            "AUDIO_STORAGE_UNAVAILABLE",
            "Audio storage is temporarily unavailable.",
            503,
        )

    question.input_audio_key = key
    try:
        db.add(question)
        db.flush()
    except Exception:
        db.rollback()
        try:
            store.delete(key)
        except OSError:
            logger.warning("Question input cleanup requires retry.")
        raise

    # If acknowledgement of COMMIT is lost, retain the file for reconciliation:
    # the database transaction might have committed successfully.
    db.commit()
    return question
