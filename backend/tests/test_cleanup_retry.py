from contextlib import contextmanager
import threading

import pytest

from backend.tests.test_auth_api import auth_client
from backend.tests.test_session_api import (
    session_client,
    room_admin_client,
    mutate_session,
    cleanup_record,
)
from backend.app.main import app
from backend.app.services.cleanup_retry import CleanupRetryLoop, SessionCleanupBatch
from backend.app.services.worker_coordinator import get_worker_coordinator
from database.base import utc_now
from database.session import get_session


@contextmanager
def session_factory():
    generator = app.dependency_overrides[get_session]()
    try:
        yield next(generator)
    finally:
        generator.close()


def test_batch_retries_incomplete_cleanup(room_admin_client):
    _, admin = room_admin_client
    coordinator = app.dependency_overrides[get_worker_coordinator]()
    mutate_session(status="stopping", stop_requested_at=utc_now())

    batch = SessionCleanupBatch(
        session_factory, coordinator=coordinator, room_admin=admin,
    )
    admin.fail = True
    batch()

    state, worker_done, room_done = cleanup_record()
    assert state == "stopping"
    assert worker_done is not None
    assert room_done is None

    admin.fail = False
    # Includes a cursor wrap before revisiting the failed session.
    for _ in range(3):
        batch()

    state, worker_after, room_after = cleanup_record()
    assert state == "stopped"
    assert worker_after == worker_done
    assert room_after is not None


def test_batch_leaves_active_sessions_alone(room_admin_client):
    _, admin = room_admin_client
    coordinator = app.dependency_overrides[get_worker_coordinator]()
    mutate_session(status="active")

    batch = SessionCleanupBatch(
        session_factory, coordinator=coordinator, room_admin=admin,
    )
    batch()
    assert cleanup_record() == ("active", None, None)
    assert admin.calls == []


def test_loop_runs_and_stops():
    called = threading.Event()
    loop = CleanupRetryLoop(called.set, interval_seconds=0.1)
    try:
        loop.start()
        assert called.wait(timeout=3)
    finally:
        loop.stop()
    assert not loop._thread.is_alive()


def test_loop_recovers_after_batch_error(caplog):
    called = threading.Event()
    attempts = []

    def batch():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("private-test-detail")
        called.set()

    loop = CleanupRetryLoop(batch, interval_seconds=0.1)
    try:
        loop.start()
        assert called.wait(timeout=3)
    finally:
        loop.stop()

    assert len(attempts) >= 2
    assert "cleanup_retry_batch_failed" in caplog.text
    assert "private-test-detail" not in caplog.text


def test_loop_rejects_duplicate_start():
    loop = CleanupRetryLoop(lambda: None, interval_seconds=0.1)
    try:
        loop.start()
        with pytest.raises(RuntimeError):
            loop.start()
    finally:
        loop.stop()


@pytest.mark.parametrize("interval", [0, 61])
def test_invalid_interval_rejected(interval):
    with pytest.raises(ValueError):
        CleanupRetryLoop(lambda: None, interval_seconds=interval)


@pytest.mark.parametrize("size", [0, 21])
def test_invalid_batch_size_rejected(size):
    with pytest.raises(ValueError):
        SessionCleanupBatch(
            session_factory,
            coordinator=None,
            room_admin=None,
            batch_size=size,
        )


from fastapi.testclient import TestClient
from backend.tests.test_worker_app import configured_worker
from backend.app.services import cleanup_retry


def test_application_starts_and_stops_retry_loop(
    configured_worker, monkeypatch,
):
    called = threading.Event()

    class FakeBatch:
        def __init__(self, *args, **kwargs):
            pass

        def __call__(self):
            called.set()

    monkeypatch.setenv("SESSION_CLEANUP_RETRY_ENABLED", "true")
    monkeypatch.setenv("SESSION_CLEANUP_RETRY_INTERVAL_SECONDS", "0.1")
    monkeypatch.setattr(cleanup_retry, "SessionCleanupBatch", FakeBatch)

    with TestClient(app):
        loop = app.state.cleanup_retry_loop
        assert loop is not None
        assert called.wait(timeout=3)

    assert not loop._thread.is_alive()
    assert app.state.cleanup_retry_loop is None
    assert app.state.worker_coordinator is None


def test_application_can_disable_retry_loop(configured_worker, monkeypatch):
    def unexpected_batch(*args, **kwargs):
        raise AssertionError("Disabled retry loop must not create a batch.")

    monkeypatch.setenv("SESSION_CLEANUP_RETRY_ENABLED", "false")
    monkeypatch.setattr(
        cleanup_retry, "SessionCleanupBatch", unexpected_batch,
    )

    with TestClient(app):
        assert app.state.worker_coordinator is not None
        assert app.state.cleanup_retry_loop is None
