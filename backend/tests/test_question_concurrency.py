"""Concurrent job coordination using committed, isolated PostgreSQL fixtures."""

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

from backend.app.models.identity import Session, User
from backend.app.models.questions import Question
from backend.app.services.audio_multipart import AudioSubmission
from backend.app.services.audio_storage import PrivateAudioStore
from backend.app.services.audio_validation import validate_wav
from backend.app.services.question_ingestion import ingest_question
from backend.app.services.question_jobs import claim_question

from test_audio_validation import make_wav


@pytest.fixture
def concurrent_jobs(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL tests.")

    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()

    with factory() as db:
        db.add(User(
            id=user_id,
            email=f"concurrency-{user_id.hex}@example.invalid",
            password_hash="synthetic-unused-password-hash",
        ))
        db.flush()
        db.add(Session(
            id=session_id,
            user_id=user_id,
            room_name=f"visionassist_{session_id}",
            status="active",
            language="en",
        ))
        db.commit()

    store = PrivateAudioStore(tmp_path / "audio")
    try:
        yield factory, user_id, session_id, store
    finally:
        with factory() as db:
            db.execute(delete(Question).where(Question.user_id == user_id))
            db.execute(delete(Session).where(Session.user_id == user_id))
            db.execute(delete(User).where(User.id == user_id))
            db.commit()
        engine.dispose()


def submission_for(session_id):
    audio = make_wav()
    submission = AudioSubmission(
        session_id=session_id,
        client_request_id=uuid.uuid4(),
        language="en",
        media_type="audio/wav",
        audio=audio,
    )
    return submission, validate_wav(audio, "audio/wav")


def test_simultaneous_retries_create_one_job_and_file(concurrent_jobs):
    factory, user_id, session_id, store = concurrent_jobs
    submission, validated = submission_for(session_id)
    barrier = threading.Barrier(3)

    def submit():
        barrier.wait(timeout=10)
        with factory() as db:
            question = ingest_question(
                db,
                user_id=user_id,
                submission=submission,
                validated=validated,
                store=store,
            )
            return question.id

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(submit) for _ in range(3)]
        ids = [future.result(timeout=30) for future in futures]

    assert len(set(ids)) == 1
    assert len(list(store.root.iterdir())) == 1


def test_competing_workers_only_one_claims(concurrent_jobs):
    factory, user_id, session_id, store = concurrent_jobs
    submission, validated = submission_for(session_id)

    with factory() as db:
        question_id = ingest_question(
            db,
            user_id=user_id,
            submission=submission,
            validated=validated,
            store=store,
        ).id

    barrier = threading.Barrier(3)

    def claim():
        worker_id = uuid.uuid4()
        barrier.wait(timeout=10)
        with factory() as db:
            result = claim_question(db, question_id, worker_id)
            accepted = result is not None
            db.commit()
            return accepted

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(claim) for _ in range(3)]
        results = [future.result(timeout=30) for future in futures]

    assert sum(results) == 1
    with factory() as db:
        question = db.get(Question, question_id)
        assert question.attempt_count == 1
        assert question.status == "transcribing"
