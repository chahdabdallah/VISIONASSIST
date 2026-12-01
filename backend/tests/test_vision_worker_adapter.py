"""Adapter tests use a fake worker; real LiveKit verification is separate."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from backend.app.services.vision_worker_adapter import VisionWorkerAdapter
from backend.app.services.worker_protocol import (
    WorkerControlCommand, WorkerStartCommand,
)


class FakeWorker:
    def __init__(self):
        self.starts = 0
        self.session_id = None
        self.subscriber = None
        self.buffer = SimpleNamespace(is_closed=False, size=0)
        self.state = SimpleNamespace(value="created")
        self.connected = asyncio.Event()
        self.frames = 0
        self.publisher = None
        self.fail_stop = False
        self.processing_state = None
        self.persisted = 0
        self.analysed = 0
        self.analysis_process = None
        self.last_processed_at = None

    async def start(self):
        self.state.value = "running"

    async def start_session(self, session_id, room_name, token_provider):
        assert await token_provider() == "synthetic-private-token"
        self.starts += 1
        self.session_id = session_id
        self.subscriber = object()
        self.connected.set()

    def get_health(self):
        return {
            "connection_state": "connected",
            "session_id": str(self.session_id),
            "room_name": f"visionassist_{self.session_id}",
            "publisher_identity": self.publisher,
            "frames_received": self.frames,
            "last_received_at": datetime.now(timezone.utc).isoformat(),
            "queue_depth": 0,
            "processing_state": self.processing_state,
            "frames_persisted": self.persisted,
            "frames_analysed": self.analysed,
            "analysis_process": self.analysis_process,
            "last_processed_at": self.last_processed_at,
        }

    async def stop(self):
        if self.fail_stop:
            raise RuntimeError("Synthetic cleanup failure.")
        self.subscriber = None
        self.buffer.is_closed = True
        self.buffer.size = 0
        self.state.value = "stopped"


def command():
    session_id = uuid.uuid4()
    return WorkerStartCommand(
        session_id=session_id,
        room_name=f"visionassist_{session_id}",
        participant_identity=f"vision_{session_id}",
        livekit_url="ws://localhost:7880",
        access_token="synthetic-private-token",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )


def test_start_status_stop_and_restart_denial():
    async def scenario():
        worker = FakeWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        assert (await adapter.handle(start)).state == "starting"
        await asyncio.wait_for(worker.connected.wait(), timeout=1)
        await asyncio.sleep(0)

        assert (await adapter.handle(start)).state == "ready"
        assert worker.starts == 1

        status = WorkerControlCommand(
            action="status", session_id=start.session_id,
        )
        reply = await adapter.handle(status)
        assert reply.camera_frame_received is False
        assert reply.processed_frame_count == 0

        worker.frames = 1
        worker.publisher = f"camera_{start.session_id}"
        reply = await adapter.handle(status)
        assert reply.camera_frame_received is True
        assert reply.processed_frame_count == 0
        assert reply.last_processed_at is None

        worker.processing_state = "running"
        worker.persisted = 3
        worker.last_processed_at = datetime.now(timezone.utc).isoformat()
        # Frames saved while the OCR/detection models still load: connected
        # ("ready"), but not "processing", and nothing counted as processed.
        worker.analysis_process = {"state": "loading"}
        reply = await adapter.handle(status)
        assert reply.state == "ready"
        assert reply.analysis_state == "loading"
        assert reply.saved_frame_count == 3
        assert reply.processed_frame_count == 0

        worker.analysis_process = {"state": "ready", "ocr_ready": True, "detector_ready": True}
        worker.analysed = 2
        reply = await adapter.handle(status)
        assert reply.state == "processing"
        assert reply.processed_frame_count == 2
        assert reply.saved_frame_count == 3
        assert reply.last_processed_at is not None

        worker.analysis_process = {"state": "restarting", "reason": "crashed"}
        reply = await adapter.handle(status)
        assert reply.state == "degraded" and reply.analysis_state == "restarting"

        worker.analysis_process = {"state": "ready", "ocr_ready": False, "detector_ready": False}
        reply = await adapter.handle(status)
        assert reply.state == "degraded" and reply.analysis_state == "unavailable"

        stop = WorkerControlCommand(
            action="stop", session_id=start.session_id,
        )
        assert (await adapter.handle(stop)).cleanup_complete
        assert (await adapter.handle(stop)).cleanup_complete
        assert (await adapter.handle(start)).state == "error"

    asyncio.run(scenario())


def test_wrong_session_does_not_control_worker():
    async def scenario():
        worker = FakeWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)
        reply = await adapter.handle(WorkerControlCommand(
            action="stop", session_id=uuid.uuid4(),
        ))
        assert reply.state == "unavailable"
        assert not adapter.terminal
        await adapter.stop()

    asyncio.run(scenario())


def test_failed_cleanup_is_not_reported_as_success():
    async def scenario():
        worker = FakeWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)
        worker.fail_stop = True
        reply = await adapter.handle(WorkerControlCommand(
            action="stop", session_id=start.session_id,
        ))
        assert reply.state == "error"
        assert reply.cleanup_complete is False

    asyncio.run(scenario())


def test_other_publisher_is_not_camera_evidence():
    async def scenario():
        worker = FakeWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)
        worker.frames = 1
        worker.publisher = "unrelated-camera"
        reply = await adapter.handle(WorkerControlCommand(
            action="status", session_id=start.session_id,
        ))
        assert reply.camera_frame_received is False
        await adapter.stop()

    asyncio.run(scenario())

def test_connection_failure_reports_error():
    class FailingWorker(FakeWorker):
        async def start_session(self, session_id, room_name, token_provider):
            raise RuntimeError("Synthetic connection failure.")

    async def scenario():
        worker = FailingWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(
            asyncio.shield(adapter.connection_task), timeout=1,
        )

    # Check the task failure through status rather than allowing it to escape.
    async def verify():
        worker = FailingWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.gather(
            adapter.connection_task, return_exceptions=True,
        )
        reply = await adapter.handle(WorkerControlCommand(
            action="status", session_id=start.session_id,
        ))
        assert reply.state == "error"
        assert not reply.camera_frame_received
        assert reply.processed_frame_count == 0
        assert await adapter.stop()

    asyncio.run(verify())


def test_stop_during_connection_cancels_start():
    class SlowWorker(FakeWorker):
        async def start_session(self, session_id, room_name, token_provider):
            self.connected.set()
            await asyncio.Event().wait()

    async def scenario():
        worker = SlowWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)

        reply = await asyncio.wait_for(
            adapter.handle(WorkerControlCommand(
                action="stop", session_id=start.session_id,
            )),
            timeout=2,
        )
        assert reply.state == "stopped"
        assert reply.cleanup_complete
        assert adapter.connection_task.done()
        assert (await adapter.handle(start)).state == "error"

    asyncio.run(scenario())


def test_expired_credential_is_not_reused_for_reconnect():
    class ProviderWorker(FakeWorker):
        async def start_session(self, session_id, room_name, token_provider):
            self.provider = token_provider
            await super().start_session(
                session_id, room_name, token_provider,
            )

    async def scenario():
        worker = ProviderWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)

        start.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        try:
            await worker.provider()
        except RuntimeError:
            pass
        else:
            raise AssertionError("Expired credential was reused.")
        await adapter.stop()

    asyncio.run(scenario())


def test_mismatched_room_health_is_rejected():
    class WrongRoomWorker(FakeWorker):
        def get_health(self):
            health = super().get_health()
            health["room_name"] = "unrelated-room"
            return health

    async def scenario():
        worker = WrongRoomWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)

        reply = await adapter.handle(WorkerControlCommand(
            action="status", session_id=start.session_id,
        ))
        assert reply.state == "error"
        assert not reply.camera_frame_received
        await adapter.stop()

    asyncio.run(scenario())

def test_refresh_updates_reconnect_token_without_second_subscription():
    from pydantic import SecretStr

    class ProviderWorker(FakeWorker):
        async def start_session(self, session_id, room_name, token_provider):
            self.provider = token_provider
            await super().start_session(
                session_id, room_name, token_provider,
            )

    async def scenario():
        worker = ProviderWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)

        refreshed = start.model_copy(update={
            "request_id": uuid.uuid4(),
            "access_token": SecretStr("synthetic-renewed-token"),
            "expires_at": start.expires_at + timedelta(minutes=1),
        })
        reply = await adapter.handle(refreshed)
        assert reply.state == "ready"
        assert await worker.provider() == "synthetic-renewed-token"
        assert worker.starts == 1

        await adapter.stop()
        assert (await adapter.handle(refreshed)).state == "error"

    asyncio.run(scenario())


def test_refresh_cannot_change_server_scope():
    async def scenario():
        worker = FakeWorker()
        adapter = VisionWorkerAdapter(lambda cmd: worker)
        start = command()
        await adapter.handle(start)
        await asyncio.wait_for(worker.connected.wait(), timeout=1)

        changed = start.model_copy(update={
            "livekit_url": "ws://unrelated.invalid:7880",
            "expires_at": start.expires_at + timedelta(minutes=1),
        })
        assert (await adapter.handle(changed)).state == "error"
        assert worker.starts == 1
        await adapter.stop()

    asyncio.run(scenario())
