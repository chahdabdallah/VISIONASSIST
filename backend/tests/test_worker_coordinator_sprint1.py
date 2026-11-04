"""Unit tests: no LiveKit, camera or PostgreSQL required."""
import asyncio
import time
from uuid import uuid4

import pytest

from backend.app.services.worker_coordinator import LocalWorkerCoordinator, WorkerBusy


class DummyWorker:
    started = []
    stopped = []
    def __init__(self, settings):
        self.settings = settings
        self.sid = None

    async def start(self):
        pass

    async def start_session(self, sid, token):
        self.sid = sid
        self.started.append(sid)

    async def stop(self):
        self.stopped.append(self.sid)

    def get_health(self):
        return {"worker_state": "running", "frames_received": 10, "connection_state": "connected"}


def test_worker_start_stop_and_duplicate(monkeypatch):
    import sys
    import types
    monkeypatch.setitem(sys.modules, "vision.worker", types.SimpleNamespace(VisionWorker=DummyWorker))
    manager = LocalWorkerCoordinator()
    sid = uuid4()
    assert manager.start(sid, "token", "ws://localhost:7880")["state"] == "running"
    with pytest.raises(WorkerBusy):
        manager.start(sid, "token", "ws://localhost:7880")
    assert manager.health(sid)["frames_received"] == 10
    assert manager.stop(sid) is True
    assert manager.health(sid)["state"] == "stopped"
    assert sid in DummyWorker.stopped


def test_worker_rejects_missing_credentials():
    manager = LocalWorkerCoordinator()
    with pytest.raises(ValueError):
        manager.start(uuid4(), "", "ws://localhost:7880")


def test_worker_unknown_stop_does_not_claim_success():
    assert LocalWorkerCoordinator().stop(uuid4()) is False


def test_worker_failed_start_is_reported(monkeypatch):
    import sys
    import types
    class Failing(DummyWorker):
        async def start_session(self, sid, token):
            raise ConnectionError("not reachable")
    monkeypatch.setitem(sys.modules, "vision.worker", types.SimpleNamespace(VisionWorker=Failing))
    manager = LocalWorkerCoordinator()
    sid = uuid4()
    with pytest.raises(RuntimeError, match="ConnectionError"):
        manager.start(sid, "token", "ws://localhost:7880")
    assert manager.health(sid)["state"] == "failed"


def test_separate_sessions_do_not_share_handle(monkeypatch):
    import sys
    import types
    monkeypatch.setitem(sys.modules, "vision.worker", types.SimpleNamespace(VisionWorker=DummyWorker))
    manager = LocalWorkerCoordinator()
    a, b = uuid4(), uuid4()
    manager.start(a, "token", "ws://localhost:7880")
    manager.start(b, "token", "ws://localhost:7880")
    try:
        assert manager.health(a)["state"] == manager.health(b)["state"] == "running"
    finally:
        manager.stop_all()
