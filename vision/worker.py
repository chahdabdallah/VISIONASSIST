"""Trusted, session-scoped ingestion worker (no public API or token creation)."""
import asyncio
import logging
from enum import Enum
from uuid import UUID

from vision.config.settings import VisionSettings, configure_logging
from vision.ingestion.frame_buffer import FrameBuffer
from vision.ingestion.livekit_subscriber import LiveKitSubscriber

logger = logging.getLogger(__name__)


class WorkerState(str, Enum):
    CREATED = "created"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"


class VisionWorker:
    def __init__(self, settings: VisionSettings):
        self.settings = settings
        self.buffer = FrameBuffer(settings.max_queue_size)
        self.state = WorkerState.CREATED
        self._shutdown_event = asyncio.Event()
        self._session_lock = asyncio.Lock()
        self.subscriber = None
        self.session_id = None
        self._start_task = None

    async def start(self):
        if self.state != WorkerState.CREATED:
            raise RuntimeError("Worker can only start once")
        self.state = WorkerState.STARTING
        logger.info("Starting vision worker")
        self.state = WorkerState.RUNNING
        logger.info("Vision worker lifecycle initialized")

    async def start_session(self, session_id: UUID, token: str | None = None,
                            room_name: str | None = None, token_provider=None):
        if not isinstance(session_id, UUID):
            raise TypeError("session_id must be a UUID")
        if token_provider is None:
            if not isinstance(token, str) or not token.strip():
                raise ValueError("Authorized LiveKit credentials are required")
        elif not callable(token_provider):
            raise TypeError("token_provider must be callable")
        expected_room = f"visionassist_{session_id}"
        if room_name is not None and room_name != expected_room:
            raise ValueError("Room name does not match session ID")
        async with self._session_lock:
            if self.state != WorkerState.RUNNING:
                raise RuntimeError("Worker must be running before starting a session")
            if self.subscriber is not None:
                raise RuntimeError("This worker already owns a session")
            if self.buffer.is_closed:
                raise RuntimeError("Worker frame buffer is closed")
            subscriber = LiveKitSubscriber(
                session_id=session_id, buffer=self.buffer,
                server_url=self.settings.livekit_url,
                participant_identity=f"vision_{session_id}",
                room_name=expected_room, frame_rate_limit=self.settings.sampling_fps,
            )
            self.subscriber = subscriber
            self.session_id = session_id
            self._start_task = asyncio.current_task()
            try:
                if token_provider is not None:
                    await subscriber.connect_with_retry(token_provider, max_attempts=3,
                                                        initial_delay=1.0, max_delay=8.0)
                else:
                    await subscriber.connect(token)
                if self.state != WorkerState.RUNNING:
                    raise asyncio.CancelledError()
            except BaseException:
                await subscriber.disconnect()
                self.subscriber = None
                self.session_id = None
                raise
            finally:
                self._start_task = None
            logger.info("Vision session started: %s", session_id)

    def get_health(self):
        if self.subscriber is not None:
            return {"worker_state": self.state.value, **self.subscriber.get_health()}
        return {
            "worker_state": self.state.value,
            "connection_state": "stopped" if self.state == WorkerState.STOPPED else "disconnected",
            "session_id": None, "room_name": None, "publisher_identity": None,
            "track_sid": None, "frames_received": 0,
            "frames_dropped": self.buffer.dropped_frames,
            "queue_depth": self.buffer.size, "last_received_at": None,
            "last_error_category": None, "started_at": None,
        }

    async def stop_session(self, session_id: UUID | None = None):
        if session_id is not None and self.session_id is not None and session_id != self.session_id:
            raise ValueError("Cannot stop a different session")
        start_task = self._start_task
        if start_task is not None and start_task is not asyncio.current_task():
            start_task.cancel()
        async with self._session_lock:
            if self.subscriber is None:
                return
            if session_id is not None and session_id != self.session_id:
                raise ValueError("Cannot stop a different session")
            subscriber = self.subscriber
            try:
                await subscriber.disconnect()
            finally:
                self.subscriber = None
                self.session_id = None
                self.buffer.clear()
                self.buffer.close()
                self._shutdown_event.set()
            logger.info("Vision session stopped")

    async def stop(self):
        start_task = self._start_task
        if start_task is not None and start_task is not asyncio.current_task():
            start_task.cancel()
        async with self._session_lock:
            if self.state == WorkerState.STOPPED:
                return
            self.state = WorkerState.STOPPING
            try:
                if self.subscriber is not None:
                    await self.subscriber.disconnect()
            finally:
                self.subscriber = None
                self.session_id = None
                self.buffer.clear()
                self.buffer.close()
                self._shutdown_event.set()
                self.state = WorkerState.STOPPED
            logger.info("Vision worker stopped")

    async def run(self):
        await self.start()
        try:
            await self._shutdown_event.wait()
        finally:
            await self.stop()


async def main():
    settings = VisionSettings.from_env()
    configure_logging(settings.log_level)
    worker = VisionWorker(settings)
    try:
        await worker.run()
    except asyncio.CancelledError:
        await worker.stop()
        raise


if __name__ == "__main__":
    asyncio.run(main())
