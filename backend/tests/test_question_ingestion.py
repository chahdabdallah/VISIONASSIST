import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.tests.test_auth_api import (
    auth_client,
    USER_ID,
    OTHER_USER_ID,
    SESSION_ID,
)
from backend.app.main import app
from backend.app.models.identity import Session, room_name_for_session
from backend.app.models.questions import Answer, Question
from database.base import utc_now
from database.session import get_session


@pytest.fixture
def question_db(auth_client):
    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        yield db
    finally:
        db.rollback()
        generator.close()


def new_question(**changes):
    now = utc_now()
    values = {
        "id": uuid.uuid4(),
        "session_id": SESSION_ID,
        "user_id": USER_ID,
        "client_request_id": uuid.uuid4(),
        "language": "en",
        "status": "queued",
        "state_changed_at": now,
        "input_audio_key": uuid.uuid4().hex + ".wav",
        "input_sha256": "a" * 64,
        "input_byte_count": 32044,
        "input_duration_ms": 1000,
        "input_sample_rate": 16000,
        "input_expires_at": now + timedelta(minutes=15),
        "available_at": now,
        "deadline_at": now + timedelta(minutes=5),
    }
    values.update(changes)
    return Question(**values)


def test_queued_question_has_no_fabricated_result(question_db):
    question = new_question()
    question_db.add(question)
    question_db.flush()
    question_db.refresh(question)

    assert question.status == "queued"
    assert question.transcript is None
    assert question.completed_at is None
    assert question.created_at.utcoffset() is not None
    assert question_db.scalar(
        select(Answer).where(Answer.question_id == question.id)
    ) is None


def test_database_rejects_wrong_session_owner(question_db):
    question_db.add(new_question(user_id=OTHER_USER_ID))
    with pytest.raises(IntegrityError):
        question_db.flush()


def test_database_rejects_duplicate_request(question_db):
    request_id = uuid.uuid4()
    question_db.add(new_question(client_request_id=request_id))
    question_db.flush()

    question_db.add(new_question(client_request_id=request_id))
    with pytest.raises(IntegrityError):
        question_db.flush()


def test_request_id_scope_allows_another_owned_session(question_db):
    request_id = uuid.uuid4()
    other_session = uuid.uuid4()
    question_db.add(Session(
        id=other_session,
        user_id=USER_ID,
        language="en",
        status="active",
        room_name=room_name_for_session(other_session),
    ))
    question_db.flush()

    question_db.add_all([
        new_question(client_request_id=request_id),
        new_question(
            session_id=other_session,
            client_request_id=request_id,
        ),
    ])
    question_db.flush()

    matches = question_db.scalars(
        select(Question).where(Question.client_request_id == request_id)
    ).all()
    assert len(matches) == 2


@pytest.mark.parametrize("changes", [
    {"language": "de"},
    {"status": "invented-state"},
    {"attempt_count": -1},
    {"input_byte_count": 0},
    {"status": "completed", "completed_at": None},
    {"lease_owner": uuid.uuid4(), "lease_expires_at": None},
    {"lease_owner": None, "lease_expires_at": utc_now()},
])
def test_invalid_question_metadata_rejected(question_db, changes):
    question_db.add(new_question(**changes))
    with pytest.raises(IntegrityError):
        question_db.flush()


def test_only_one_answer_per_question(question_db):
    question = new_question()
    question_db.add(question)
    question_db.flush()

    question_db.add(Answer(
        question_id=question.id,
        answer_text="Synthetic test fixture only.",
        uncertain=True,
    ))
    question_db.flush()

    question_db.add(Answer(
        question_id=question.id,
        answer_text="Second synthetic fixture.",
        uncertain=True,
    ))
    with pytest.raises(IntegrityError):
        question_db.flush()
