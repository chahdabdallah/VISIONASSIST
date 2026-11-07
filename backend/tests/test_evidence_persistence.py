"""Real database links with synthetic images and controlled retrieval results."""

from dataclasses import replace
from datetime import timedelta
import hashlib
import uuid

import pytest
from sqlalchemy import select

from backend.app.ai.evidence_orchestrator import EvidenceSelection
from backend.app.ai.evidence_persistence import persist_selection
from backend.app.ai.question_intent import interpret_question
from backend.app.ai.retrieval_contract import VisualEvidence
from backend.app.ai.retrieval_jobs import claim_retrieval
from backend.app.models.questions import QuestionEvidence
from backend.app.services.question_evidence import question_evidence_ids
from backend.app.services.question_jobs import QuestionJobError
from database.base import utc_now
from vision.storage.orm_models import VisualFrame

from test_auth_api import auth_client
from test_question_upload_api import upload_setup
from test_transcription_jobs import speech_job
from test_retrieval_handoff import handoff
from test_evidence_orchestrator import image_bytes


@pytest.fixture
def setup_evidence(speech_job):
    db, question = handoff(speech_job)
    question.transcript = "What was on that door earlier?"
    db.commit()
    worker_id = uuid.uuid4()
    assert claim_retrieval(db, question.id, worker_id)
    db.commit()
    intent = interpret_question(
        question.transcript, question.language, question.created_at,
    )

    captured = question.created_at - timedelta(minutes=1)
    processed = captured + timedelta(seconds=1)
    item = VisualEvidence(
        frame_id=uuid.uuid4(),
        session_id=question.session_id,
        captured_at=captured,
        processed_at=processed,
        expires_at=utc_now() + timedelta(minutes=5),
        score=0.9,
        image_bytes=image_bytes(),
        image_mime_type="image/jpeg",
    )
    db.add(VisualFrame(
        frame_id=item.frame_id,
        session_id=item.session_id,
        captured_at=captured,
        received_at=captured,
        processed_at=processed,
        image_path="synthetic-private-frame.jpg",
        width=8,
        height=8,
        processing_status="completed",
    ))
    db.commit()
    return db, question, worker_id, intent, item


def persist(setup, items):
    db, question, worker_id, intent, item = setup
    return persist_selection(
        db,
        question_id=question.id,
        worker_id=worker_id,
        intent=intent,
        selection=EvidenceSelection("selected", tuple(items)),
    )


def test_evidence_and_provenance_persist(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    persist(setup_evidence, [item])
    db.commit()
    db.refresh(question)

    assert question.status == "generating"
    assert question.retrieval_metadata["intent"] == "historical_memory"
    link = db.scalar(select(QuestionEvidence).where(
        QuestionEvidence.question_id == question.id,
    ))
    assert link.frame_id == item.frame_id
    assert link.retrieval_rank == 0
    assert link.similarity_score == 0.9
    assert link.image_sha256 == hashlib.sha256(item.image_bytes).hexdigest()


def test_matching_retry_does_not_duplicate_links(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    persist(setup_evidence, [item])
    db.commit()
    persist(setup_evidence, [item])
    db.commit()
    links = list(db.scalars(select(QuestionEvidence).where(
        QuestionEvidence.question_id == question.id,
    )))
    assert len(links) == 1


def test_conflicting_retry_rejected(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    persist(setup_evidence, [item])
    db.commit()
    with pytest.raises(QuestionJobError):
        persist(setup_evidence, [replace(item, score=0.8)])


def test_deleted_frame_cannot_be_linked(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    db.delete(db.get(VisualFrame, item.frame_id))
    db.commit()
    with pytest.raises(QuestionJobError):
        persist(setup_evidence, [item])


def test_frame_deletion_removes_evidence_link(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    persist(setup_evidence, [item])
    db.commit()
    db.delete(db.get(VisualFrame, item.frame_id))
    db.commit()
    assert question_evidence_ids(
        db, question_id=question.id, user_id=question.user_id,
    ) == []
    assert question.retrieval_metadata["selection_fingerprint"]


def test_wrong_session_evidence_rejected(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    with pytest.raises(QuestionJobError):
        persist(setup_evidence, [
            replace(item, session_id=uuid.uuid4()),
        ])


def test_changed_database_timestamp_rejected(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    db.get(VisualFrame, item.frame_id).captured_at -= timedelta(seconds=1)
    db.commit()
    with pytest.raises(QuestionJobError):
        persist(setup_evidence, [item])


def test_missing_evidence_is_safe_failure(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    persist_selection(
        db,
        question_id=question.id,
        worker_id=worker_id,
        intent=intent,
        selection=EvidenceSelection("unavailable", reason="NO_VALID_EVIDENCE"),
    )
    db.commit()
    db.refresh(question)
    assert question.status == "failed"
    assert question.last_error_code == "EVIDENCE_UNAVAILABLE"
    assert question.lease_owner is None
    assert question_evidence_ids(
        db, question_id=question.id, user_id=question.user_id,
    ) == []



def test_history_preserves_retrieval_rank(setup_evidence):
    db, question, worker_id, intent, first = setup_evidence
    second = replace(
        first, frame_id=uuid.uuid4(), score=0.8,
        captured_at=first.captured_at - timedelta(seconds=1),
    )
    db.add(VisualFrame(
        frame_id=second.frame_id,
        session_id=second.session_id,
        captured_at=second.captured_at,
        received_at=second.captured_at,
        processed_at=second.processed_at,
        image_path="another-synthetic-private-frame.jpg",
        width=8, height=8, processing_status="completed",
    ))
    db.commit()
    persist(setup_evidence, [first, second])
    db.commit()

    assert question_evidence_ids(
        db, question_id=question.id, user_id=question.user_id,
    ) == [first.frame_id, second.frame_id]


def test_expired_selection_rejected_before_linking(setup_evidence):
    db, question, worker_id, intent, item = setup_evidence
    with pytest.raises(QuestionJobError):
        persist(setup_evidence, [
            replace(item, expires_at=utc_now() - timedelta(seconds=1)),
        ])
    assert question_evidence_ids(
        db, question_id=question.id, user_id=question.user_id,
    ) == []
