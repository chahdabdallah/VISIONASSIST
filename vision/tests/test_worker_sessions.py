from types import SimpleNamespace
from uuid import uuid4

import pytest

from vision.worker import VisionWorker, WorkerState


class FakeSubscriber:
    instances = []

    def __init__(self, session_id, buffer, server_url,
                 participant_identity, room_name, frame_rate_limit):
        self.session_id = session_id
        self.buffer = buffer
        self.room_name = room_name
        self.participant_identity = participant_identity
        self.frame_rate_limit = frame_rate_limit
        self.connected = False
        self.disconnected = False
        FakeSubscriber.instances.append(self)

    async def connect(self, token):
        self.connected = True

    async def disconnect(self):
        self.disconnected = True

    def get_health(self):
        return {
            "connection_state": "connected",
            "session_id": str(self.session_id),
            "room_name": self.room_name,
        }


@pytest.fixture
def worker(monkeypatch):
    FakeSubscriber.instances.clear()
    monkeypatch.setattr("vision.worker.LiveKitSubscriber", FakeSubscriber)
    settings = SimpleNamespace(
        max_queue_size=30,
        livekit_url="ws://localhost:7880",
        sampling_fps=1.0,
    )
    return VisionWorker(settings)


@pytest.mark.asyncio
async def test_start_authorized_session(worker):
    session_id = uuid4()
    await worker.start()
    await worker.start_session(session_id, "synthetic-token")

    assert worker.state == WorkerState.RUNNING
    assert worker.session_id == session_id
    assert worker.subscriber.connected
    assert worker.subscriber.room_name == f"visionassist_{session_id}"
    assert worker.subscriber.participant_identity == f"vision_{session_id}"

    await worker.stop()

@pytest.mark.asyncio
async def test_worker_uses_configured_sampling_rate(worker):
    worker.settings.sampling_fps = 1.5

    await worker.start()
    await worker.start_session(uuid4(), "synthetic-token")

    assert worker.subscriber.frame_rate_limit == 1.5

    await worker.stop()


@pytest.mark.asyncio
async def test_session_requires_running_worker(worker):
    with pytest.raises(RuntimeError):
        await worker.start_session(uuid4(), "synthetic-token")


@pytest.mark.asyncio
async def test_session_requires_credentials(worker):
    await worker.start()

    with pytest.raises(ValueError):
        await worker.start_session(uuid4(), "")

    await worker.stop()


@pytest.mark.asyncio
async def test_reject_incorrect_room(worker):
    await worker.start()

    with pytest.raises(ValueError):
        await worker.start_session(uuid4(), "synthetic-token", "wrong-room")

    await worker.stop()


@pytest.mark.asyncio
async def test_prevent_duplicate_session(worker):
    await worker.start()
    await worker.start_session(uuid4(), "synthetic-token")

    with pytest.raises(RuntimeError):
        await worker.start_session(uuid4(), "another-token")

    assert len(FakeSubscriber.instances) == 1
    await worker.stop()


@pytest.mark.asyncio
async def test_stop_session_releases_resources(worker):
    session_id = uuid4()
    await worker.start()
    await worker.start_session(session_id, "synthetic-token")

    subscriber = worker.subscriber
    await worker.stop_session(session_id)

    assert subscriber.disconnected
    assert worker.subscriber is None
    assert worker.session_id is None
    assert worker.buffer.is_closed

    await worker.stop()


@pytest.mark.asyncio
async def test_cannot_stop_another_session(worker):
    session_id = uuid4()
    await worker.start()
    await worker.start_session(session_id, "synthetic-token")

    with pytest.raises(ValueError):
        await worker.stop_session(uuid4())

    assert worker.session_id == session_id
    await worker.stop()


@pytest.mark.asyncio
async def test_worker_health_reports_session(worker):
    session_id = uuid4()
    await worker.start()
    await worker.start_session(session_id, "synthetic-token")

    health = worker.get_health()

    assert health["worker_state"] == "running"
    assert health["connection_state"] == "connected"
    assert health["session_id"] == str(session_id)

    await worker.stop()


@pytest.mark.asyncio
async def test_connect_failure_cleans_up(worker, monkeypatch):
    async def fail_connect(self, token):
        raise ConnectionError("Synthetic connection failure")

    monkeypatch.setattr(FakeSubscriber, "connect", fail_connect)

    await worker.start()

    with pytest.raises(ConnectionError):
        await worker.start_session(uuid4(), "synthetic-token")

    assert worker.subscriber is None
    assert worker.session_id is None
    assert FakeSubscriber.instances[0].disconnected

    await worker.stop()


@pytest.mark.asyncio
async def test_worker_uses_trusted_token_provider(worker, monkeypatch):
    session_id = uuid4()
    received_tokens = []

    async def token_provider():
        return "synthetic-authorized-token"

    async def fake_retry(self, provider, **kwargs):
        received_tokens.append(await provider())
        self.connected = True

    monkeypatch.setattr(
        FakeSubscriber,
        "connect_with_retry",
        fake_retry,
        raising=False,
    )

    await worker.start()

    await worker.start_session(
        session_id,
        token_provider=token_provider,
    )

    assert received_tokens == ["synthetic-authorized-token"]
    assert worker.session_id == session_id
    assert worker.subscriber.connected

    await worker.stop()
