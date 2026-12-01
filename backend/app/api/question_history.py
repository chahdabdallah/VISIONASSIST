"""Authenticated, owner-scoped question and answer history."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session as DBSession

from backend.app.api.auth import current_user
from backend.app.models.identity import Session, User
from backend.app.models.questions import Answer, Question
from backend.app.services.dashboard_pagination import decode_cursor, encode_cursor, utc
from database.base import utc_now
from database.session import get_session


router = APIRouter()


class QuestionHistoryItem(BaseModel):
    question_id: uuid.UUID
    session_id: uuid.UUID
    status: Literal["queued", "transcribing", "retrieving", "generating", "synthesizing", "completed", "failed", "canceled"]
    language: Literal["en", "fr"]
    transcript: str | None
    answer_text: str | None
    uncertain: bool | None
    evidence_frame_ids: list[uuid.UUID]
    created_at: datetime
    completed_at: datetime | None
    audio_url: str | None


class QuestionHistoryPage(BaseModel):
    items: list[QuestionHistoryItem]
    next_cursor: str | None


def require_owned_session(db: DBSession, session_id: uuid.UUID, user_id: uuid.UUID) -> None:
    owned = db.scalar(select(Session.id).where(Session.id == session_id, Session.user_id == user_id))
    if owned is None:
        raise HTTPException(status_code=404, detail="Session not found.")


@router.get("/questions", response_model=QuestionHistoryPage, tags=["Questions"])
def question_history(
    response: Response,
    session_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=2048),
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    require_owned_session(db, session_id, user.id)
    position = decode_cursor(cursor, "questions", session_id)
    query = select(Question).where(Question.session_id == session_id, Question.user_id == user.id)
    if position is not None:
        moment, question_id = position
        query = query.where(or_(Question.created_at < moment, and_(Question.created_at == moment, Question.id < question_id)))
    rows = list(db.scalars(query.order_by(Question.created_at.desc(), Question.id.desc()).limit(limit + 1)))
    has_more, rows = len(rows) > limit, rows[:limit]
    completed_ids = [row.id for row in rows if row.status == "completed"]
    answers = {
        answer.question_id: answer
        for answer in db.scalars(select(Answer).where(Answer.question_id.in_(completed_ids)))
    } if completed_ids else {}
    from backend.app.services.question_evidence import question_evidence_ids
    items = []
    for row in rows:
        answer = answers.get(row.id)
        if row.status == "completed" and answer is None:
            raise HTTPException(status_code=503, detail="Question result unavailable.")
        items.append(QuestionHistoryItem(
            question_id=row.id, session_id=row.session_id, status=row.status,
            language=row.language, transcript=row.transcript,
            answer_text=answer.answer_text if answer else None,
            uncertain=answer.uncertain if answer else None,
            evidence_frame_ids=question_evidence_ids(db, question_id=row.id, user_id=user.id),
            audio_url=(
                f"/api/v1/questions/{row.id}/audio"
                if answer is not None
                and answer.audio_key is not None
                and answer.audio_mime_type == "audio/wav"
                and answer.audio_deleted_at is None
                and answer.audio_expires_at is not None
                and answer.audio_expires_at > utc_now()
                else None
            ),
            created_at=utc(row.created_at),
            completed_at=utc(row.completed_at) if row.completed_at is not None else None,
        ))
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        next_cursor = encode_cursor("questions", session_id, last.created_at, last.id)
    response.headers["Cache-Control"] = "private, no-store"
    return QuestionHistoryPage(items=items, next_cursor=next_cursor)
