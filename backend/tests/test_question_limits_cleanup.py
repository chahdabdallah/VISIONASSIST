"""Submission limits and retryable cleanup with synthetic private media."""

import uuid
from datetime import timedelta

import pytest

from backend.app.core.config import get_settings
from backend.app.models.questions import Answer, Question
from backend.app.services.question_cleanup import cleanup_question_audio
from database.base import utc_now

from test_question_upload_api import auth_client, upload_setup, upload


def queued(setup):
    client, db, store = setup
    response = upload(client)
    assert response.status_code == 202, response.text
    return db.get(Question, uuid.UUID(response.json()["question_id"]))


def test_pending_limit_rejects_before_storage(upload_setup, monkeypatch):
    client, db, store = upload_setup
    monkeypatch.setattr(get_settings(), "question_max_pending_per_user", 1)
    queued(upload_setup)

    response = upload(client)
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "QUESTION_RATE_LIMIT"
    assert len(list(store.root.iterdir())) == 1


def test_retry_bypasses_new_job_limit(upload_setup, monkeypatch):
    client, db, store = upload_setup
    monkeypatch.setattr(get_settings(), "question_max_pending_per_user", 1)
    request_id = uuid.uuid4()
    first = upload(client, request_id=request_id)
    second = upload(client, request_id=request_id)

    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert len(list(store.root.iterdir())) == 1


def test_recent_limit_counts_finished_jobs(upload_setup, monkeypatch):
    client, db, store = upload_setup
    monkeypatch.setattr(get_settings(), "question_rate_limit_per_minute", 1)
    question = queued(upload_setup)
    question.status = "failed"
    db.commit()

    assert upload(client).status_code == 429
    assert len(list(store.root.iterdir())) == 1


def test_fresh_queued_input_is_retained(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)

    cleanup_question_audio(db, question.id, store)
    db.commit()

    assert question.input_deleted_at is None
    assert store.read(question.input_audio_key).startswith(b"RIFF")


def test_failed_question_input_is_deleted(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.status = "failed"
    db.commit()

    cleanup_question_audio(db, question.id, store)
    db.commit()

    assert question.input_deleted_at is not None
    with pytest.raises(FileNotFoundError):
        store.read(question.input_audio_key)


def test_expired_queue_fails_and_deletes_input(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.input_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()

    cleanup_question_audio(db, question.id, store)
    db.commit()

    assert question.status == "failed"
    assert question.last_error_code == "INPUT_EXPIRED"
    assert question.input_deleted_at is not None
    assert list(store.root.iterdir()) == []


def test_cleanup_is_repeatable(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.status = "failed"
    db.commit()

    cleanup_question_audio(db, question.id, store)
    db.commit()
    deleted_at = question.input_deleted_at
    cleanup_question_audio(db, question.id, store)
    db.commit()

    assert question.input_deleted_at == deleted_at
    assert list(store.root.iterdir()) == []


def test_already_missing_file_gets_deletion_marker(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.status = "failed"
    store.delete(question.input_audio_key)
    db.commit()

    cleanup_question_audio(db, question.id, store)
    db.commit()
    assert question.input_deleted_at is not None


def test_failed_delete_can_retry(upload_setup, monkeypatch):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.status = "failed"
    db.commit()
    actual_delete = store.delete

    def unavailable(key):
        raise OSError("Synthetic storage failure.")

    monkeypatch.setattr(store, "delete", unavailable)
    with pytest.raises(OSError):
        cleanup_question_audio(db, question.id, store)
    db.rollback()

    question = db.get(Question, question.id)
    assert question.input_deleted_at is None
    monkeypatch.setattr(store, "delete", actual_delete)

    cleanup_question_audio(db, question.id, store)
    db.commit()
    assert question.input_deleted_at is not None


def test_completed_answer_retained_until_expiry(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question.status = "completed"
    question.completed_at = utc_now()
    answer = Answer(
        question_id=question.id,
        answer_text="Synthetic answer.",
        uncertain=True,
        audio_key=store.save(b"synthetic-answer"),
        audio_mime_type="audio/wav",
        audio_expires_at=utc_now() + timedelta(minutes=5),
    )
    db.add(answer)
    db.commit()

    cleanup_question_audio(db, question.id, store)
    db.commit()

    assert question.input_deleted_at is not None
    assert answer.audio_deleted_at is None
    assert store.read(answer.audio_key) == b"synthetic-answer"

    answer.audio_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()
    cleanup_question_audio(db, question.id, store)
    db.commit()

    assert answer.audio_deleted_at is not None
    assert list(store.root.iterdir()) == []
