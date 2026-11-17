"""Periodic maintenance using real PostgreSQL and controlled runner fixtures."""

import asyncio
import threading
import uuid
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from backend.app.core.config import get_settings
from backend.app.models.questions import Question
from backend.app.services.question_maintenance import (
    QuestionMaintenanceBatch,
    question_maintenance,
)
from database.base import utc_now

from test_question_upload_api import auth_client, upload_setup, upload


def queued(setup):
    client, db, store = setup
    response = upload(client)
    assert response.status_code == 202
    return db.get(Question, uuid.UUID(response.json()["question_id"]))


def factory_for(db):
    @contextmanager
    def factory():
        try:
            yield db
        except Exception:
            db.rollback()
            raise
    return factory


def run_until_maintained(batch, db, question_id):
    """Walk the bounded cursor until a target row is reached, even on a reused DB."""
    total = db.scalar(select(func.count()).select_from(Question)) or 0
    max_batches = (total + batch.batch_size - 1) // batch.batch_size + 2
    for _ in range(max_batches):
        batch()
        db.expire_all()
        question = db.get(Question, question_id)
        if question is not None and question.input_deleted_at is not None:
            return question
    pytest.fail("Maintenance cursor did not reach the target question.")


def test_batch_reconciles_and_deletes_expired_input(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question_id = question.id
    question.input_expires_at = utc_now() - timedelta(seconds=1)
    db.commit()

    batch = QuestionMaintenanceBatch(factory_for(db), store)
    saved = run_until_maintained(batch, db, question_id)

    assert saved.status == "failed"
    assert saved.input_deleted_at is not None
    assert list(store.root.iterdir()) == []


def test_batch_preserves_fresh_queue(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question_id = question.id

    batch = QuestionMaintenanceBatch(factory_for(db), store)
    batch()
    db.expire_all()
    saved = db.get(Question, question_id)

    assert saved.status == "queued"
    assert saved.input_deleted_at is None
    assert store.read(saved.input_audio_key).startswith(b"RIFF")


def test_cursor_wraps_for_later_cleanup(upload_setup):
    client, db, store = upload_setup
    question = queued(upload_setup)
    question_id = question.id
    batch = QuestionMaintenanceBatch(factory_for(db), store, batch_size=1)

    batch()
    question = db.get(Question, question_id)
    question.status = "failed"
    db.commit()

    saved = run_until_maintained(batch, db, question_id)
    assert saved.input_deleted_at is not None


@pytest.mark.parametrize("size", [0, 21])
def test_invalid_batch_size(size):
    with pytest.raises(ValueError):
        QuestionMaintenanceBatch(None, None, batch_size=size)


def test_disabled_runner_starts_no_task(monkeypatch):
    monkeypatch.setattr(get_settings(), "question_maintenance_enabled", False)
    app = SimpleNamespace(state=SimpleNamespace())

    async def scenario():
        async with question_maintenance(app):
            assert app.state.question_maintenance_task is None

    asyncio.run(scenario())


def test_runner_executes_and_stops(monkeypatch, tmp_path):
    import sqlalchemy.orm
    import database.session
    import backend.app.services.question_maintenance as maintenance

    ran = threading.Event()
    monkeypatch.setattr(get_settings(), "question_maintenance_enabled", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(database.session, "get_engine", lambda: object())
    monkeypatch.setattr(
        sqlalchemy.orm, "sessionmaker", lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        maintenance, "QuestionMaintenanceBatch",
        lambda factory, store: ran.set,
    )
    app = SimpleNamespace(state=SimpleNamespace())

    async def scenario():
        async with question_maintenance(app):
            task = app.state.question_maintenance_task
            for _ in range(100):
                if ran.is_set():
                    break
                await asyncio.sleep(0.01)
            assert ran.is_set()
            assert not task.done()
        assert task.done()
        assert app.state.question_maintenance_task is None

    asyncio.run(scenario())
