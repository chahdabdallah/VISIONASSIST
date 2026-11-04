"""Restart reconciliation tests; no model inference is performed."""

import uuid
from datetime import timedelta

from backend.app.models.identity import Session
from backend.app.models.questions import Question
from backend.app.services.question_jobs import claim_question
from backend.app.services.question_recovery import reconcile_question
from database.base import utc_now

from test_question_upload_api import auth_client, upload_setup, upload


def queued(setup):
    client, db, store = setup
    response = upload(client)
    assert response.status_code == 202
    return db.get(Question, uuid.UUID(response.json()["question_id"]))


def test_fresh_queue_is_preserved(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    reconcile_question(db, question.id)
    db.commit()
    assert question.status == "queued"
    assert question.last_error_code is None


def test_live_lease_is_preserved(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    worker = uuid.uuid4()
    claim_question(db, question.id, worker)
    db.commit()

    reconcile_question(db, question.id)
    db.commit()
    assert question.status == "transcribing"
    assert question.lease_owner == worker


def test_expired_lease_is_reconciled_after_reload(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question_id = question.id
    claim_question(db, question_id, uuid.uuid4())
    question.lease_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()
    db.expunge_all()

    recovered = reconcile_question(db, question_id)
    db.commit()
    assert recovered.status == "failed"
    assert recovered.last_error_code == "PROCESSING_INTERRUPTED"
    assert recovered.transcript is None
    assert recovered.lease_owner is None
    assert recovered.lease_expires_at is None


def test_deadline_failure_is_repeatable(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.deadline_at = utc_now() - timedelta(seconds=1)
    db.commit()

    reconcile_question(db, question.id)
    db.commit()
    changed_at = question.state_changed_at
    reconcile_question(db, question.id)
    db.commit()

    assert question.status == "failed"
    assert question.last_error_code == "QUESTION_TIMEOUT"
    assert question.state_changed_at == changed_at


def test_expired_input_fails_question(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.input_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()

    reconcile_question(db, question.id)
    db.commit()
    assert question.status == "failed"
    assert question.last_error_code == "INPUT_EXPIRED"


def test_stop_cancels_unfinished_question(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    claim_question(db, question.id, uuid.uuid4())
    session = db.get(Session, question.session_id)
    session.stop_requested_at = utc_now()
    db.commit()

    reconcile_question(db, question.id)
    db.commit()
    assert question.status == "canceled"
    assert question.last_error_code == "SESSION_ENDED"
    assert question.lease_owner is None


def test_missing_question_is_harmless(upload_setup):
    client, db, store = upload_setup
    assert reconcile_question(db, uuid.uuid4()) is None
