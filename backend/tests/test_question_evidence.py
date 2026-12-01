"""Evidence association integration tests using synthetic database records."""

import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from backend.app.core.security import create_access_token
from backend.app.models.identity import Session
from backend.app.models.questions import Question, QuestionEvidence
from backend.app.services.question_evidence import (
    question_evidence_ids,
    record_question_evidence,
)
from backend.app.services.question_jobs import (
    QuestionJobError,
    advance_question,
    claim_question,
)
from database.base import utc_now
from vision.storage.orm_models import VisualFrame

from test_question_upload_api import (
    auth_client, upload_setup, upload, USER_ID, SESSION_ID,
)


@pytest.fixture
def evidence_setup(upload_setup):
    client, db, store = upload_setup
    response = upload(client)
    assert response.status_code == 202
    question_id = uuid.UUID(response.json()["question_id"])
    worker_id = uuid.uuid4()

    claim_question(db, question_id, worker_id)
    question = db.get(Question, question_id)
    question.transcript = "Synthetic evidence test."
    db.commit()
    advance_question(db, question_id, worker_id, "retrieving")
    db.commit()

    now = utc_now()
    frame = VisualFrame(
        frame_id=uuid.uuid4(),
        session_id=SESSION_ID,
        captured_at=now,
        received_at=now,
        image_path="synthetic-fixture-no-real-image.png",
        width=100,
        height=100,
        processing_status="completed",
    )
    db.add(frame)
    db.commit()
    return client, db, question_id, worker_id, frame.frame_id


def record(setup, frame_ids=None, user_id=USER_ID, worker_id=None):
    client, db, question_id, actual_worker, frame_id = setup
    return record_question_evidence(
        db,
        question_id=question_id,
        user_id=user_id,
        worker_id=worker_id or actual_worker,
        frame_ids=[frame_id] if frame_ids is None else frame_ids,
    )


def test_valid_evidence_and_repeat_are_idempotent(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    record(evidence_setup)
    db.commit()
    record(evidence_setup, [frame_id, frame_id])
    db.commit()

    rows = db.scalars(select(QuestionEvidence).where(
        QuestionEvidence.question_id == question_id,
    )).all()
    assert len(rows) == 1
    assert question_evidence_ids(
        db, question_id=question_id, user_id=USER_ID,
    ) == [frame_id]


def test_poll_returns_actual_frame_id_without_path(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    record(evidence_setup)
    db.commit()

    response = client.get(
        f"/api/v1/questions/{question_id}",
        headers={"Authorization": "Bearer " + create_access_token(USER_ID)},
    )
    assert response.status_code == 200
    assert response.json()["evidence_frame_ids"] == [str(frame_id)]
    assert "synthetic-fixture" not in response.text
    assert "image_path" not in response.text


def test_wrong_user_cannot_record(evidence_setup):
    with pytest.raises(QuestionJobError):
        record(evidence_setup, user_id=uuid.uuid4())


def test_wrong_worker_cannot_record(evidence_setup):
    with pytest.raises(QuestionJobError):
        record(evidence_setup, worker_id=uuid.uuid4())


def test_missing_frame_rejected(evidence_setup):
    with pytest.raises(QuestionJobError):
        record(evidence_setup, [uuid.uuid4()])


def test_saved_frame_can_be_linked_before_analysis_finishes(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    db.get(VisualFrame, frame_id).processing_status = "pending"
    db.commit()
    record(evidence_setup)
    db.commit()
    assert question_evidence_ids(
        db, question_id=question_id, user_id=USER_ID,
    ) == [frame_id]


def test_cross_session_frame_rejected(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    other_session_id = uuid.uuid4()
    db.add(Session(
        id=other_session_id,
        user_id=USER_ID,
        room_name=f"visionassist_{other_session_id}",
        status="active",
        language="en",
    ))
    db.flush()
    db.get(VisualFrame, frame_id).session_id = other_session_id
    db.commit()

    with pytest.raises(QuestionJobError):
        record(evidence_setup)
    assert question_evidence_ids(
        db, question_id=question_id, user_id=USER_ID,
    ) == []


def test_wrong_owner_reads_no_evidence(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    record(evidence_setup)
    db.commit()
    assert question_evidence_ids(
        db, question_id=question_id, user_id=uuid.uuid4(),
    ) == []


def test_frame_delete_cascades_link_but_preserves_question(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    record(evidence_setup)
    db.commit()

    db.execute(delete(VisualFrame).where(VisualFrame.frame_id == frame_id))
    db.commit()

    assert db.get(Question, question_id) is not None
    assert db.scalar(select(QuestionEvidence.id).where(
        QuestionEvidence.question_id == question_id,
    )) is None
    assert question_evidence_ids(
        db, question_id=question_id, user_id=USER_ID,
    ) == []


def test_question_delete_cascades_link_but_preserves_frame(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    record(evidence_setup)
    db.commit()

    db.execute(delete(Question).where(Question.id == question_id))
    db.commit()

    assert db.get(VisualFrame, frame_id) is not None
    assert db.scalar(select(QuestionEvidence.id).where(
        QuestionEvidence.question_id == question_id,
    )) is None


def test_database_rejects_duplicate_link(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    record(evidence_setup)
    db.commit()

    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(QuestionEvidence(
                question_id=question_id,
                frame_id=frame_id,
            ))
            db.flush()


def test_database_rejects_missing_frame(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(QuestionEvidence(
                question_id=question_id,
                frame_id=uuid.uuid4(),
            ))
            db.flush()


def test_failed_analysis_does_not_invalidate_saved_image_evidence(evidence_setup):
    client, db, question_id, worker_id, frame_id = evidence_setup
    record(evidence_setup)
    db.commit()
    db.get(VisualFrame, frame_id).processing_status = "failed"
    db.commit()

    assert question_evidence_ids(
        db, question_id=question_id, user_id=USER_ID,
    ) == [frame_id]
