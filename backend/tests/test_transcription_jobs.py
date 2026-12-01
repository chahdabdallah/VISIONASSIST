"""Persisted STT transitions using PostgreSQL and synthetic results."""

from dataclasses import replace
from datetime import timedelta
import uuid

import pytest

from backend.app.models.identity import Session
from backend.app.services.question_jobs import QuestionJobError
from backend.app.speech.engine import Transcript
from backend.app.speech.jobs import (
    prepare_speech_job, finish_speech_job, fail_speech_job,
)
from database.base import utc_now

from test_auth_api import auth_client
from test_question_upload_api import upload_setup, SESSION_ID
from test_question_ingestion import new_question


@pytest.fixture
def speech_job(upload_setup):
    client, db, store = upload_setup
    question = new_question()
    db.add(question)
    db.commit()
    worker_id = uuid.uuid4()
    job = prepare_speech_job(db, question.id, worker_id)
    db.commit()
    assert job is not None
    return db, question, job


def result(language="en"):
    return Transcript(
        text="Synthetic question?",
        language=language,
        elapsed_seconds=0.1,
        model_revision="synthetic-test-revision",
        compute_type="int8",
        segment_count=1,
        mean_log_probability=-0.2,
        mean_no_speech_probability=0.01,
    )


def test_claim_persists_transcribing(speech_job):
    db, question, job = speech_job
    db.refresh(question)
    assert question.status == "transcribing"
    assert question.lease_owner == job.worker_id
    assert question.attempt_count == 1
    assert question.transcript is None


def test_finish_persists_transcript_and_next_state(speech_job):
    db, question, job = speech_job
    finish_speech_job(db, job, result())
    db.commit()
    db.refresh(question)
    assert question.transcript == "Synthetic question?"
    assert question.status == "retrieving"


def test_auto_detected_language_is_persisted_for_answer_and_voice(speech_job):
    db, question, original_job = speech_job
    question.transcription_metadata = {"requested_language": "auto"}
    db.commit()
    job = replace(original_job, language="auto")

    finish_speech_job(db, job, result(language="fr"))
    db.commit()
    db.refresh(question)

    assert question.language == "fr"
    assert question.transcription_metadata["requested_language"] == "auto"
    assert question.transcription_metadata["language"] == "fr"


def test_prepare_speech_job_preserves_auto_detection_request(upload_setup):
    client, db, store = upload_setup
    question = new_question(
        transcription_metadata={"requested_language": "auto"},
    )
    db.add(question)
    db.commit()

    job = prepare_speech_job(db, question.id, uuid.uuid4())
    assert job is not None and job.language == "auto"


def test_duplicate_claim_creates_no_second_attempt(speech_job):
    db, question, job = speech_job
    assert prepare_speech_job(db, question.id, uuid.uuid4()) is None
    db.commit()
    db.refresh(question)
    assert question.attempt_count == 1


def test_wrong_worker_cannot_finish(speech_job):
    db, question, job = speech_job
    with pytest.raises(QuestionJobError):
        finish_speech_job(
            db, replace(job, worker_id=uuid.uuid4()), result(),
        )
    assert question.transcript is None


def test_wrong_language_cannot_finish(speech_job):
    db, question, job = speech_job
    with pytest.raises(QuestionJobError):
        finish_speech_job(db, job, result(language="fr"))
    assert question.transcript is None


def test_stopped_session_cancels_without_transcript(speech_job):
    db, question, job = speech_job
    db.get(Session, SESSION_ID).stop_requested_at = utc_now()
    db.commit()
    assert fail_speech_job(db, job, "STT_INFERENCE_FAILED") is False
    db.commit()
    db.refresh(question)
    assert question.status == "canceled"
    assert question.transcript is None
    assert question.lease_owner is None


def test_expired_lease_rejects_late_result(speech_job):
    db, question, job = speech_job
    question.lease_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()
    with pytest.raises(QuestionJobError):
        finish_speech_job(db, job, result())
    assert question.transcript is None


def test_failure_is_safe_and_repeatable(speech_job):
    db, question, job = speech_job
    assert fail_speech_job(db, job, "PRIVATE_INTERNAL_DETAILS") is True
    db.commit()
    assert fail_speech_job(db, job, "STT_NO_SPEECH") is False
    db.commit()
    db.refresh(question)
    assert question.status == "failed"
    assert question.last_error_code == "STT_INFERENCE_FAILED"
    assert "PRIVATE" not in question.last_error_message
    assert question.transcript is None
    assert question.lease_owner is None


def test_deleted_input_cannot_finish(speech_job):
    db, question, job = speech_job
    question.input_deleted_at = utc_now()
    db.commit()
    with pytest.raises(QuestionJobError):
        finish_speech_job(db, job, result())
    assert question.transcript is None


def test_repeated_finish_is_rejected(speech_job):
    db, question, job = speech_job
    finish_speech_job(db, job, result())
    db.commit()
    with pytest.raises(QuestionJobError):
        finish_speech_job(db, job, result())
    assert question.status == "retrieving"
