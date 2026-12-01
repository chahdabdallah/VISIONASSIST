"""Session-scoped evidence associations; no visual processing is duplicated."""

import uuid

from sqlalchemy import select

from backend.app.models.questions import Question, QuestionEvidence
from backend.app.services.question_jobs import (
    QuestionJobError,
    leased_question,
)


def record_question_evidence(
    db, *, question_id, user_id, worker_id, frame_ids,
):
    """Record validated associations; caller commits the transaction."""
    from vision.storage.orm_models import VisualFrame

    if (
        not isinstance(frame_ids, (list, tuple))
        or len(frame_ids) > 32
        or any(not isinstance(value, uuid.UUID) for value in frame_ids)
    ):
        raise QuestionJobError("Invalid evidence identifiers.")

    question = leased_question(db, question_id, worker_id)
    if (
        question.user_id != user_id
        or question.status not in {"retrieving", "generating"}
    ):
        raise QuestionJobError("Evidence recording is unavailable.")

    requested = sorted(set(frame_ids), key=str)
    if not requested:
        return []

    frames = list(db.scalars(
        select(VisualFrame)
        .where(
            VisualFrame.frame_id.in_(requested),
            VisualFrame.session_id == question.session_id,
            VisualFrame.processing_status.in_(
                ("pending", "processing", "completed", "failed")
            ),
        )
        .order_by(VisualFrame.frame_id)
        .with_for_update(read=True)
    ))
    if len(frames) != len(requested):
        raise QuestionJobError(
            "Evidence must contain saved frames from this session."
        )

    existing = set(db.scalars(
        select(QuestionEvidence.frame_id).where(
            QuestionEvidence.question_id == question.id,
            QuestionEvidence.frame_id.in_(requested),
        )
    ))
    for frame_id in requested:
        if frame_id not in existing:
            db.add(QuestionEvidence(
                question_id=question.id,
                frame_id=frame_id,
            ))
    db.flush()
    return requested


def question_evidence_ids(db, *, question_id, user_id):
    """Return existing, owned-session evidence, even if analysis is pending."""
    from vision.storage.orm_models import VisualFrame

    return list(db.scalars(
        select(QuestionEvidence.frame_id)
        .join(Question, Question.id == QuestionEvidence.question_id)
        .join(
            VisualFrame,
            VisualFrame.frame_id == QuestionEvidence.frame_id,
        )
        .where(
            Question.id == question_id,
            Question.user_id == user_id,
            VisualFrame.session_id == Question.session_id,
        )
        .order_by(
            QuestionEvidence.retrieval_rank.asc().nulls_last(),
            QuestionEvidence.created_at,
            QuestionEvidence.id,
        )
    ))
