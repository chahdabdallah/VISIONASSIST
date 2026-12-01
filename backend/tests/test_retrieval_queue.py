import asyncio

from backend.app.ai.retrieval_queue import RetrievalQueue
from backend.app.ai.retrieval_contract import UnavailableM2Adapter
from backend.app.models.identity import Session
from backend.app.services.question_evidence import question_evidence_ids
from database.base import utc_now

from test_auth_api import auth_client
from test_question_upload_api import upload_setup
from test_transcription_jobs import speech_job
from test_evidence_persistence import setup_evidence
from test_question_maintenance import factory_for


def ready(setup):
    db, question, worker_id, intent, item = setup
    question.lease_owner = None
    question.lease_expires_at = None
    question.retrieval_metadata = {"handoff": "pending"}
    db.commit()
    return db, question, item


class Adapter:
    def __init__(self, item):
        self.item = item
        self.calls = 0
        self.before_return = None

    async def retrieve(self, request):
        self.calls += 1
        assert request.session_id == self.item.session_id
        if self.before_return:
            self.before_return()
        return (self.item,)


def test_queue_connects_real_database_evidence(setup_evidence):
    db, question, item = ready(setup_evidence)
    adapter = Adapter(item)
    queue = RetrievalQueue(factory_for(db), adapter, minimum_score=0.5)

    assert asyncio.run(queue.run_once()) is True
    db.refresh(question)
    assert question.status == "generating"
    assert question_evidence_ids(
        db, question_id=question.id, user_id=question.user_id,
    ) == [item.frame_id]
    assert asyncio.run(queue.run_once()) is False
    assert adapter.calls == 1


def test_missing_m2_produces_honest_failure(setup_evidence):
    db, question, item = ready(setup_evidence)
    queue = RetrievalQueue(
        factory_for(db), UnavailableM2Adapter(), minimum_score=0.5,
    )
    assert asyncio.run(queue.run_once())
    db.refresh(question)
    assert question.status == "failed"
    assert question.last_error_code == "EVIDENCE_UNAVAILABLE"


def test_ambiguous_question_does_not_search(setup_evidence):
    db, question, item = ready(setup_evidence)
    question.transcript = "What is in front of me now compared with earlier?"
    db.commit()
    adapter = Adapter(item)
    queue = RetrievalQueue(factory_for(db), adapter, minimum_score=0.5)

    assert asyncio.run(queue.run_once())
    db.refresh(question)
    assert question.last_error_code == "CLARIFICATION_REQUIRED"
    assert adapter.calls == 0


def test_stop_during_retrieval_discards_result(setup_evidence):
    db, question, item = ready(setup_evidence)
    adapter = Adapter(item)

    def stop():
        db.get(Session, question.session_id).stop_requested_at = utc_now()
        db.commit()

    adapter.before_return = stop
    queue = RetrievalQueue(factory_for(db), adapter, minimum_score=0.5)
    assert asyncio.run(queue.run_once())
    db.refresh(question)
    assert question.status == "canceled"
    assert question_evidence_ids(
        db, question_id=question.id, user_id=question.user_id,
    ) == []



def test_frame_deleted_during_retrieval_is_not_linked(setup_evidence):
    from vision.storage.orm_models import VisualFrame

    db, question, item = ready(setup_evidence)
    adapter = Adapter(item)

    def remove():
        db.delete(db.get(VisualFrame, item.frame_id))
        db.commit()

    adapter.before_return = remove
    queue = RetrievalQueue(factory_for(db), adapter, minimum_score=0.5)
    assert asyncio.run(queue.run_once())
    db.refresh(question)
    assert question.status == "failed"
    assert question.last_error_code == "EVIDENCE_CHANGED"
    assert question_evidence_ids(
        db, question_id=question.id, user_id=question.user_id,
    ) == []
