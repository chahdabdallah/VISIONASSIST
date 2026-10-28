"""Question-job coordination using PostgreSQL and synthetic fixtures."""

import uuid
from datetime import timedelta

import pytest

from backend.app.models.identity import Session
from backend.app.models.questions import Answer, Question
from backend.app.services.question_jobs import (
    QuestionJobError,
    advance_question,
    claim_question,
    renew_question_lease,
)
from database.base import utc_now

from test_question_upload_api import auth_client, upload_setup, upload


def queued(setup):
    client, db, store = setup
    response = upload(client)
    assert response.status_code == 202, response.text
    return db.get(Question, uuid.UUID(response.json()["question_id"]))


def test_claim_persists_worker_lease(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()

    claimed = claim_question(db, question.id, worker)
    db.commit()
    db.expire_all()

    saved = db.get(Question, question.id)
    assert claimed is not None
    assert saved.status == "transcribing"
    assert saved.lease_owner == worker
    assert saved.lease_expires_at > utc_now()
    assert saved.attempt_count == 1


def test_second_claim_is_rejected(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    assert claim_question(db, question.id, uuid.uuid4()) is not None
    db.commit()
    assert claim_question(db, question.id, uuid.uuid4()) is None
    assert question.attempt_count == 1


def test_wrong_worker_cannot_advance(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    claim_question(db, question.id, uuid.uuid4())
    db.commit()

    with pytest.raises(QuestionJobError):
        advance_question(db, question.id, uuid.uuid4(), "retrieving")


def test_transcript_required_before_retrieval(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()
    claim_question(db, question.id, worker)
    db.commit()

    with pytest.raises(QuestionJobError):
        advance_question(db, question.id, worker, "retrieving")
    assert question.status == "transcribing"


def test_cannot_skip_processing_stage(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()
    claim_question(db, question.id, worker)
    db.commit()

    with pytest.raises(QuestionJobError):
        advance_question(db, question.id, worker, "generating")


def test_ordered_transitions_require_answer(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()
    claim_question(db, question.id, worker)
    question.transcript = "Synthetic test question."
    db.commit()

    for target in ("retrieving", "generating", "synthesizing"):
        advance_question(db, question.id, worker, target)
        db.commit()

    with pytest.raises(QuestionJobError):
        advance_question(db, question.id, worker, "completed")

    db.add(Answer(
        question_id=question.id,
        answer_text="Synthetic fixture answer.",
        uncertain=True,
    ))
    db.commit()
    advance_question(db, question.id, worker, "completed")
    db.commit()

    assert question.completed_at is not None
    assert question.lease_owner is None
    assert question.lease_expires_at is None
    assert question.status == "completed"


def test_expired_worker_cannot_advance(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()
    claim_question(db, question.id, worker)
    question.lease_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()

    with pytest.raises(QuestionJobError):
        advance_question(db, question.id, worker, "retrieving")


def test_stopped_session_blocks_worker(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()
    claim_question(db, question.id, worker)
    session = db.get(Session, question.session_id)
    session.status = "stopping"
    session.stop_requested_at = utc_now()
    db.commit()

    with pytest.raises(QuestionJobError):
        renew_question_lease(db, question.id, worker)


def test_lease_renewal_is_bounded(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()
    claim_question(db, question.id, worker)
    question.deadline_at = utc_now() + timedelta(seconds=10)
    db.commit()

    renew_question_lease(db, question.id, worker, lease_seconds=120)
    db.commit()
    assert question.lease_expires_at <= question.deadline_at


@pytest.mark.parametrize("seconds", [0, 121])
def test_invalid_lease_duration(upload_setup, seconds):
    client, db, store = upload_setup
    question = queued(upload_setup)
    with pytest.raises(QuestionJobError):
        claim_question(db, question.id, uuid.uuid4(), lease_seconds=seconds)
