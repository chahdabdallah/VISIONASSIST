"""Queue-to-transcript integration with controlled inference."""

import pytest

from backend.app.speech.engine import SpeechError
from backend.app.speech.queue import SpeechQueue
from backend.app.models.identity import Session
from database.base import utc_now

from test_auth_api import auth_client
from test_question_upload_api import upload_setup, SESSION_ID
from test_question_ingestion import new_question
from test_question_maintenance import factory_for
from test_transcription_jobs import result


class Processor:
    def __init__(self):
        self.calls = 0
        self.error = None
        self.before_result = None

    def transcribe_job(self, job, store, *, still_authorized):
        self.calls += 1
        assert still_authorized()
        if self.before_result:
            self.before_result()
        if self.error:
            raise SpeechError(self.error)
        return result()


def setup_queue(upload_setup):
    client, db, store = upload_setup
    question = new_question()
    db.add(question)
    db.commit()
    processor = Processor()
    queue = SpeechQueue(factory_for(db), processor, store)
    return db, question, processor, queue


def test_queue_persists_transcript_and_diagnostics(upload_setup):
    db, question, processor, queue = setup_queue(upload_setup)
    assert queue.run_once() is True
    db.refresh(question)
    assert question.status == "retrieving"
    assert question.transcript == "Synthetic question?"
    assert question.transcription_metadata["engine"] == "faster-whisper"
    assert question.transcription_metadata["elapsed_seconds"] == 0.1


def test_polling_again_does_not_repeat_transcription(upload_setup):
    db, question, processor, queue = setup_queue(upload_setup)
    assert queue.run_once()
    assert queue.run_once() is False
    assert processor.calls == 1
    db.refresh(question)
    assert question.attempt_count == 1


@pytest.mark.parametrize("code", ["STT_NO_SPEECH", "STT_TIMEOUT"])
def test_processing_failure_is_persisted(upload_setup, code):
    db, question, processor, queue = setup_queue(upload_setup)
    processor.error = code
    assert queue.run_once()
    db.refresh(question)
    assert question.status == "failed"
    assert question.last_error_code == code
    assert question.transcript is None
    assert question.lease_owner is None


def test_stop_during_inference_discards_result(upload_setup):
    db, question, processor, queue = setup_queue(upload_setup)

    def stop():
        db.get(Session, SESSION_ID).stop_requested_at = utc_now()
        db.commit()

    processor.before_result = stop
    assert queue.run_once()
    db.refresh(question)
    assert question.status == "canceled"
    assert question.transcript is None


def test_inactive_session_is_not_processed(upload_setup):
    db, question, processor, queue = setup_queue(upload_setup)
    db.get(Session, SESSION_ID).status = "stopped"
    db.commit()
    assert queue.run_once() is False
    assert processor.calls == 0



def test_expired_worker_is_reconciled(upload_setup):
    from datetime import timedelta
    import uuid

    db, question, processor, queue = setup_queue(upload_setup)
    question.status = "transcribing"
    question.lease_owner = uuid.uuid4()
    question.lease_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()

    assert queue.reconcile_pending() == 1
    db.refresh(question)
    assert question.status == "failed"
    assert question.last_error_code == "PROCESSING_INTERRUPTED"
    assert question.transcript is None
    assert question.lease_owner is None


def test_reconciliation_preserves_fresh_queue(upload_setup):
    db, question, processor, queue = setup_queue(upload_setup)
    assert queue.reconcile_pending() == 0
    db.refresh(question)
    assert question.status == "queued"
