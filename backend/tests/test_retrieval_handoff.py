import uuid

from backend.app.ai.retrieval_jobs import claim_retrieval
from backend.app.services.question_recovery import reconcile_question
from backend.app.speech.jobs import finish_speech_job

from test_auth_api import auth_client
from test_question_upload_api import upload_setup
from test_transcription_jobs import speech_job, result


def handoff(speech_job):
    db, question, job = speech_job
    finish_speech_job(db, job, result())
    db.commit()
    return db, question


def test_speech_releases_lease_for_retrieval(speech_job):
    db, question = handoff(speech_job)
    db.refresh(question)
    assert question.status == "retrieving"
    assert question.lease_owner is None
    assert question.lease_expires_at is None
    assert question.retrieval_metadata["handoff"] == "pending"


def test_pending_handoff_survives_reconciliation(speech_job):
    db, question = handoff(speech_job)
    reconcile_question(db, question.id)
    db.commit()
    db.refresh(question)
    assert question.status == "retrieving"
    assert question.transcript == "Synthetic question?"


def test_only_one_worker_claims_handoff(speech_job):
    db, question = handoff(speech_job)
    worker_id = uuid.uuid4()
    assert claim_retrieval(db, question.id, worker_id) is not None
    db.commit()
    assert claim_retrieval(db, question.id, uuid.uuid4()) is None
    db.refresh(question)
    assert question.lease_owner == worker_id
    assert question.attempt_count == 1


def test_stopped_session_cannot_claim(speech_job):
    from backend.app.models.identity import Session

    db, question = handoff(speech_job)
    db.get(Session, question.session_id).status = "stopped"
    db.commit()
    assert claim_retrieval(db, question.id, uuid.uuid4()) is None
