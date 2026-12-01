"""Authenticated audio question submission."""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from backend.app.api.auth import current_user
from backend.app.core.config import get_settings
from backend.app.models.identity import User
from backend.app.services.audio_multipart import read_audio_submission
from backend.app.services.audio_storage import (
    PrivateAudioStore,
    default_audio_root,
)
from backend.app.services.audio_validation import validate_wav
from backend.app.services.question_ingestion import ingest_question
from database.session import get_session


router = APIRouter()


class QuestionAccepted(BaseModel):
    question_id: uuid.UUID
    session_id: uuid.UUID
    status: str
    language: str
    created_at: datetime


def get_audio_store():
    return PrivateAudioStore(default_audio_root())


def persist_submission(db, user_id, submission, settings, store):
    validated = validate_wav(
        submission.audio,
        submission.media_type,
        max_bytes=settings.question_audio_max_bytes,
    )
    return ingest_question(
        db,
        user_id=user_id,
        submission=submission,
        validated=validated,
        store=store,
        retention_seconds=settings.question_audio_retention_seconds,
    )


@router.post(
    "/questions/audio",
    response_model=QuestionAccepted,
    status_code=202,
    tags=["Questions"],
)
async def upload_question_audio(
    request: Request,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    store: PrivateAudioStore = Depends(get_audio_store),
):
    from starlette.concurrency import run_in_threadpool

    settings = get_settings()
    submission = await read_audio_submission(
        request,
        max_audio_bytes=settings.question_audio_max_bytes,
        timeout_seconds=settings.question_upload_timeout_seconds,
    )

    question = await run_in_threadpool(
        persist_submission,
        db,
        user.id,
        submission,
        settings,
        store,
    )

    return QuestionAccepted(
        question_id=question.id,
        session_id=question.session_id,
        status=question.status,
        language=submission.language,
        created_at=question.created_at.astimezone(timezone.utc),
    )


from fastapi import HTTPException
from sqlalchemy import select

from backend.app.models.questions import Answer, Question


class QuestionError(BaseModel):
    code: str
    message: str


class QuestionStatusResponse(BaseModel):
    question_id: uuid.UUID
    session_id: uuid.UUID
    status: str
    language: str
    transcript: str | None
    answer_text: str | None
    uncertain: bool | None
    evidence_frame_ids: list[uuid.UUID]
    audio_url: str | None
    created_at: datetime
    completed_at: datetime | None
    error: QuestionError | None


@router.get(
    "/questions/{question_id}",
    response_model=QuestionStatusResponse,
    tags=["Questions"],
)
def get_question_status(
    question_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    question = db.scalar(
        select(Question).where(
            Question.id == question_id,
            Question.user_id == user.id,
        )
    )
    if question is None:
        raise HTTPException(status_code=404)

    answer = None
    if question.status == "completed":
        answer = db.scalar(
            select(Answer).where(Answer.question_id == question.id)
        )
        if answer is None:
            # Never represent incomplete persisted output as a valid answer.
            raise HTTPException(status_code=503)

    error = None
    if question.last_error_code is not None:
        error = QuestionError(
            code=question.last_error_code,
            message=question.last_error_message or "Question processing failed.",
        )

    from backend.app.services.question_evidence import question_evidence_ids

    return QuestionStatusResponse(
        question_id=question.id,
        session_id=question.session_id,
        status=question.status,
        language=question.language,
        transcript=question.transcript,
        answer_text=answer.answer_text if answer is not None else None,
        uncertain=answer.uncertain if answer is not None else None,
        evidence_frame_ids=question_evidence_ids(
            db, question_id=question.id, user_id=user.id,
        ),
        audio_url=(
            f"/api/v1/questions/{question.id}/audio"
            if answer is not None
            and answer.audio_key is not None
            and answer.audio_mime_type == "audio/wav"
            and answer.audio_deleted_at is None
            and answer.audio_expires_at is not None
            and answer.audio_expires_at > utc_now()
            else None
        ),
        created_at=question.created_at.astimezone(timezone.utc),
        completed_at=(
            question.completed_at.astimezone(timezone.utc)
            if question.completed_at is not None else None
        ),
        error=error,
    )


from fastapi.responses import Response

from database.base import utc_now


_PRIVATE_AUDIO_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
}


@router.get(
    "/questions/{question_id}/audio",
    tags=["Questions"],
)
def get_question_audio(
    question_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    store: PrivateAudioStore = Depends(get_audio_store),
):
    question = db.scalar(
        select(Question).where(
            Question.id == question_id,
            Question.user_id == user.id,
        )
    )
    if question is None:
        raise HTTPException(status_code=404)

    if question.status in {"failed", "canceled"}:
        raise HTTPException(status_code=409)

    if question.status != "completed":
        return Response(
            status_code=202,
            headers={**_PRIVATE_AUDIO_HEADERS, "Retry-After": "2"},
        )

    answer = db.scalar(
        select(Answer).where(Answer.question_id == question.id)
    )
    if (
        answer is None
        or answer.audio_key is None
        or answer.audio_deleted_at is not None
        or answer.audio_expires_at is None
        or answer.audio_expires_at <= utc_now()
    ):
        raise HTTPException(status_code=404)

    if answer.audio_mime_type != "audio/wav":
        raise HTTPException(status_code=503)

    try:
        data = store.read_bounded(
            answer.audio_key, max_bytes=10 * 1024 * 1024,
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404) from None
    except (OSError, ValueError):
        raise HTTPException(status_code=503) from None

    # Verify the stored representation before declaring its MIME type.
    import io
    import wave

    try:
        with wave.open(io.BytesIO(data), "rb") as audio:
            if (
                audio.getcomptype() != "NONE"
                or audio.getnchannels() != 1
                or audio.getsampwidth() != 2
                or audio.getframerate() <= 0
                or audio.getnframes() <= 0
            ):
                raise ValueError("Invalid answer audio.")
            expected = audio.getnframes() * 2
            if len(audio.readframes(audio.getnframes())) != expected:
                raise ValueError("Truncated answer audio.")
    except (wave.Error, EOFError, ValueError):
        raise HTTPException(status_code=503) from None

    return Response(
        content=data,
        media_type="audio/wav",
        headers=_PRIVATE_AUDIO_HEADERS,
    )
