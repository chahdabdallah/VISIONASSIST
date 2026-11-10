"""Persist an authorized retrieval result; callers commit atomically."""

import hashlib
import json

from sqlalchemy import select

from backend.app.ai.evidence_images import valid_image
from backend.app.ai.question_intent import IntentKind
from backend.app.models.questions import QuestionEvidence
from backend.app.services.question_evidence import record_question_evidence
from backend.app.services.question_jobs import (
    QuestionJobError, advance_question, leased_question,
)
from database.base import utc_now


def persist_selection(
    db, *, question_id, worker_id, intent, selection,
):
    from vision.storage.orm_models import VisualFrame

    question = leased_question(db, question_id, worker_id)
    if (
        question.transcript != intent.transcript
        or question.language != intent.language
        or question.created_at != intent.anchor
    ):
        raise QuestionJobError("Retrieval question context changed.")

    items = selection.evidence
    if len(items) > 10:
        raise QuestionJobError("Too many evidence items.")
    fingerprint = hashlib.sha256(json.dumps([
        [
            str(item.frame_id),
            item.score,
            hashlib.sha256(item.image_bytes).hexdigest(),
        ]
        for item in items
    ], separators=(",", ":")).encode()).hexdigest()

    metadata = question.retrieval_metadata or {}
    if question.status == "generating":
        if (
            selection.status == "selected"
            and metadata.get("selection_fingerprint") == fingerprint
        ):
            return question
        raise QuestionJobError("Conflicting retrieval retry.")
    if question.status != "retrieving":
        raise QuestionJobError("Retrieval stage is unavailable.")

    now = utc_now()
    provenance = {
        "handoff": "claimed",
        "rule_version": intent.rule_version,
        "intent": intent.kind.value,
        "anchor": intent.anchor.isoformat(),
        "start": intent.start.isoformat() if intent.start else None,
        "end": (
            now.isoformat()
            if intent.kind == IntentKind.CURRENT
            else intent.end.isoformat() if intent.end else None
        ),
        "outcome": selection.status,
        "reason": selection.reason,
        "evaluated_at": now.isoformat(),
    }

    if selection.status != "selected":
        if items:
            raise QuestionJobError("Invalid unavailable-evidence result.")
        question.retrieval_metadata = provenance
        question.status = "failed"
        question.state_changed_at = now
        question.last_error_code = (
            "CLARIFICATION_REQUIRED"
            if selection.status == "clarification_required"
            else "EVIDENCE_UNAVAILABLE"
        )
        question.last_error_message = (
            intent.clarification
            if selection.status == "clarification_required"
            else (
                "No suitable visual evidence is available."
                if question.language == "en"
                else "Aucune preuve visuelle appropri\u00e9e n'est disponible."
            )
        )
        question.lease_owner = None
        question.lease_expires_at = None
        db.flush()
        return question

    if not items or len({item.frame_id for item in items}) != len(items):
        raise QuestionJobError("Invalid evidence selection.")

    for item in items:
        if (
            item.session_id != question.session_id
            or item.deleted
            or item.expires_at <= now
            or item.processing_status not in {
                "pending", "processing", "completed", "failed",
            }
            or (
                item.processed_at is not None
                and item.processed_at > now
            )
            or item.captured_at > now
            or not valid_image(item.image_bytes, item.image_mime_type)
        ):
            raise QuestionJobError("Evidence is no longer available.")
        if (
            (item.captured_at > now if intent.kind == IntentKind.CURRENT
             else item.captured_at > intent.anchor)
            or (intent.start is not None and item.captured_at < intent.start)
            or (
                intent.kind != IntentKind.CURRENT
                and intent.end is not None
                and item.captured_at > intent.end
            )
        ):
            raise QuestionJobError("Evidence is outside the requested time.")

        frame = db.scalar(
            select(VisualFrame).where(
                VisualFrame.frame_id == item.frame_id,
                VisualFrame.session_id == question.session_id,
            ).with_for_update(read=True)
        )
        if (
            frame is None
            or frame.captured_at != item.captured_at
            or frame.processing_status not in {
                "pending", "processing", "completed", "failed",
            }
            or (
                item.processing_status == "completed"
                and (
                    frame.processing_status != "completed"
                    or frame.processed_at != item.processed_at
                )
            )
        ):
            raise QuestionJobError("Stored evidence changed.")

    record_question_evidence(
        db,
        question_id=question.id,
        user_id=question.user_id,
        worker_id=worker_id,
        frame_ids=[item.frame_id for item in items],
    )
    for rank, item in enumerate(items):
        link = db.scalar(select(QuestionEvidence).where(
            QuestionEvidence.question_id == question.id,
            QuestionEvidence.frame_id == item.frame_id,
        ))
        link.retrieval_rank = rank
        link.similarity_score = item.score
        link.image_sha256 = hashlib.sha256(item.image_bytes).hexdigest()

    provenance["selection_fingerprint"] = fingerprint
    question.retrieval_metadata = provenance
    question.last_error_code = None
    question.last_error_message = None
    return advance_question(db, question.id, worker_id, "generating")
