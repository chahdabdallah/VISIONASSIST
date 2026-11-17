"""Persisted lease recovery across separate worker processes."""

import os
import subprocess
import sys
import time
import uuid

from backend.app.models.questions import Question
from backend.app.services.question_ingestion import ingest_question

from test_question_concurrency import concurrent_jobs, submission_for


CHILD = """
import os
import uuid
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.services.question_jobs import claim_question
from backend.app.services.question_recovery import reconcile_question

engine = create_engine(
    os.environ["TEST_DATABASE_URL"],
    hide_parameters=True,
    connect_args={"connect_timeout": 5},
)
factory = sessionmaker(bind=engine, expire_on_commit=False)
question_id = uuid.UUID(os.environ["VERIFY_QUESTION_ID"])

with factory() as db:
    if os.environ["VERIFY_ACTION"] == "claim":
        question = claim_question(
            db, question_id, uuid.uuid4(), lease_seconds=1,
        )
        if question is None:
            raise SystemExit(2)
        db.commit()
        # The separate process exits after committing its lease without
        # completing the job, which leaves a realistic abandoned lease for
        # the recovery process to reconcile.
        engine.dispose()
        raise SystemExit(0)
    else:
        question = reconcile_question(db, question_id)
        db.commit()
        if question.status != "failed":
            raise SystemExit(3)
        if question.last_error_code != "PROCESSING_INTERRUPTED":
            raise SystemExit(4)
        if question.lease_owner is not None:
            raise SystemExit(5)
engine.dispose()
"""


def test_fresh_process_reconciles_abrupt_worker_exit(concurrent_jobs):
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

    environment = os.environ.copy()
    environment["VERIFY_QUESTION_ID"] = str(question_id)

    environment["VERIFY_ACTION"] = "claim"
    first = subprocess.run(
        [sys.executable, "-c", CHILD],
        env=environment,
        capture_output=True,
        timeout=30,
    )
    assert first.returncode == 0, "Worker claim process failed."

    time.sleep(1.2)

    environment["VERIFY_ACTION"] = "recover"
    second = subprocess.run(
        [sys.executable, "-c", CHILD],
        env=environment,
        capture_output=True,
        timeout=30,
    )
    assert second.returncode == 0, "Fresh recovery process failed."

    with factory() as db:
        question = db.get(Question, question_id)
        assert question.status == "failed"
        assert question.last_error_code == "PROCESSING_INTERRUPTED"
        assert question.transcript is None
        assert question.lease_owner is None
        assert question.lease_expires_at is None
