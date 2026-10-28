import pytest

from vision.worker import VisionWorker, WorkerState
from vision.config.settings import VisionSettings
from vision.ingestion.livekit_subscriber import LiveKitSubscriber
from vision.ingestion.frame_buffer import FrameBuffer
from vision.exceptions import ServiceNotReadyError

from uuid import uuid4


@pytest.fixture
def worker_settings(monkeypatch):
    monkeypatch.setenv(
        "VISION_DATABASE_URL",
        "postgresql+psycopg://test:test@localhost:5432/testdb",
    )
    monkeypatch.setenv("VISION_LIVEKIT_URL", "ws://localhost:7880")
    monkeypatch.setenv("VISION_WORKER_IDENTITY", "test-worker")

    return VisionSettings.from_env()


@pytest.mark.asyncio
async def test_worker_start_stop(worker_settings):
    worker = VisionWorker(worker_settings)

    assert worker.state == WorkerState.CREATED

    await worker.start()
    assert worker.state == WorkerState.RUNNING

    await worker.stop()
    assert worker.state == WorkerState.STOPPED
    assert worker.buffer.is_closed


@pytest.mark.asyncio
async def test_worker_cannot_start_twice(worker_settings):
    worker = VisionWorker(worker_settings)
    await worker.start()

    with pytest.raises(RuntimeError):
        await worker.start()

    await worker.stop()


@pytest.mark.asyncio
async def test_worker_stop_is_idempotent(worker_settings):
    worker = VisionWorker(worker_settings)

    await worker.stop()
    await worker.stop()

    assert worker.state == WorkerState.STOPPED


@pytest.mark.asyncio
async def test_livekit_requires_token():
    subscriber = LiveKitSubscriber(
        session_id=uuid4(),
        buffer=FrameBuffer(),
        server_url="ws://localhost:7880",
        participant_identity="vision-worker",
    )

    with pytest.raises(ValueError):
        await subscriber.connect("")


@pytest.mark.asyncio
async def test_livekit_connection_failure(monkeypatch):
    from livekit import rtc
    from vision.ingestion.livekit_subscriber import ConnectionState

    async def failed_connect(self, url, token, options=None):
        raise rtc.ConnectError("Synthetic connection failure")

    monkeypatch.setattr(rtc.Room, "connect", failed_connect)

    subscriber = LiveKitSubscriber(
        session_id=uuid4(),
        buffer=FrameBuffer(),
        server_url="ws://localhost:7880",
        participant_identity="vision-worker",
    )

    with pytest.raises(rtc.ConnectError):
        await subscriber.connect("synthetic-test-token")

    assert subscriber.state == ConnectionState.FAILED


@pytest.mark.asyncio
async def test_livekit_disconnect():
    subscriber = LiveKitSubscriber(
        session_id=uuid4(),
        buffer=FrameBuffer(),
        server_url="ws://localhost:7880",
        participant_identity="vision-worker",
    )

    await subscriber.disconnect()

    assert not subscriber.is_connected
