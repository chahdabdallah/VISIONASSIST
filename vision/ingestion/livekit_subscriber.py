"""Subscribe to an authorized LiveKit phone camera track (no token issuance).

Member 3 supplies a session-bound, subscribe-only credential. This module is
intentionally independent of database, OCR and FastAPI components.
"""
import asyncio
import logging
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID

import cv2
import numpy as np
from livekit import rtc

from vision.ingestion.frame_buffer import FrameBuffer
from vision.storage.models import FrameCandidate

logger = logging.getLogger(__name__)


class ConnectionState(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    FAILED = "failed"
    STOPPED = "stopped"


def to_bgr(frame: rtc.VideoFrame) -> np.ndarray:
    """Return an independently owned, contiguous OpenCV BGR uint8 image."""
    if frame.width <= 0 or frame.height <= 0:
        raise ValueError("Invalid video frame dimensions")
    rgba = (
        frame
        if frame.type == rtc.VideoBufferType.RGBA
        else frame.convert(rtc.VideoBufferType.RGBA)
    )
    pixels = np.frombuffer(rgba.data, dtype=np.uint8)
    expected = frame.height * frame.width * 4
    if pixels.size != expected:
        raise ValueError("Unexpected video frame buffer length")
    return cv2.cvtColor(pixels.reshape(frame.height, frame.width, 4), cv2.COLOR_RGBA2BGR)


class LiveKitSubscriber:
    """Single-session, single-camera LiveKit subscriber.

    Start with `await connect(token)`; Member 3 owns token issuance and worker
    dispatch. Stop with `await disconnect()` when a session ends.
    """

    def __init__(self, session_id: UUID, buffer: FrameBuffer, server_url: str,
                 participant_identity: str, room_name: str | None = None,
                 frame_rate_limit: float = 2.0):
        if not isinstance(session_id, UUID):
            raise TypeError("session_id must be a UUID")
        if not isinstance(buffer, FrameBuffer):
            raise TypeError("buffer must be a FrameBuffer")
        if not server_url or not server_url.startswith(("ws://", "wss://")):
            raise ValueError("A LiveKit ws:// or wss:// server URL is required")
        if not participant_identity:
            raise ValueError("Participant identity is required")
        if frame_rate_limit <= 0:
            raise ValueError("frame_rate_limit must be positive")
        self.session_id = session_id
        self.buffer = buffer
        self.server_url = server_url
        self.participant_identity = participant_identity
        self.room_name = room_name or f"visionassist_{session_id}"
        if self.room_name != f"visionassist_{session_id}":
            raise ValueError("Room must match the session UUID")
        self.camera_identity = f"camera_{session_id}"
        self.state = ConnectionState.DISCONNECTED
        self.room = None
        self._task = None
        self._stream = None
        self._track_sid = None
        self._connect_lock = asyncio.Lock()
        self._stopping = False
        self._stop_event = asyncio.Event()
        self._min_interval = 1.0 / frame_rate_limit
        self.frames_received = 0
        self.last_received_at = None
        self.last_error_category = None
        self.started_at = datetime.now(timezone.utc)

    @property
    def is_connected(self) -> bool:
        return self.state == ConnectionState.CONNECTED

    def get_health(self) -> dict:
        return {
            "connection_state": self.state.value,
            "session_id": str(self.session_id),
            "room_name": self.room_name,
            "publisher_identity": self.camera_identity if self._track_sid else None,
            "track_sid": self._track_sid,
            "frames_received": self.frames_received,
            "frames_dropped": self.buffer.dropped_frames,
            "queue_depth": self.buffer.size,
            "last_received_at": self.last_received_at.isoformat() if self.last_received_at else None,
            "last_error_category": self.last_error_category,
            "started_at": self.started_at.isoformat(),
        }

    async def connect(self, token: str):
        if not isinstance(token, str) or not token.strip():
            raise ValueError("An authorized LiveKit access token is required")
        async with self._connect_lock:
            if self._stopping or self.state == ConnectionState.STOPPED:
                raise RuntimeError("This subscriber has already stopped")
            if self.room is not None:
                raise RuntimeError("Subscriber is already connecting or connected")
            self.state = ConnectionState.CONNECTING
            room = rtc.Room()
            self.room = room
            self._register_events(room)
            try:
                await room.connect(self.server_url, token, options=rtc.RoomOptions(auto_subscribe=False))
                if room.name != self.room_name:
                    raise PermissionError("Connected room does not match authorized session")
                if room.local_participant.identity != f"vision_{self.session_id}":
                    raise PermissionError("Worker identity does not match authorized session")
                self.state = ConnectionState.CONNECTED
                for participant in room.remote_participants.values():
                    for publication in participant.track_publications.values():
                        self._request_camera(publication, participant)
                logger.info("Vision subscriber connected to session %s", self.session_id)
            except Exception as exc:
                self.last_error_category = type(exc).__name__
                self.state = ConnectionState.FAILED
                await room.disconnect()
                self.room = None
                raise

    def _is_camera(self, publication, participant) -> bool:
        return (participant.identity == self.camera_identity
                and publication.kind == rtc.TrackKind.KIND_VIDEO
                and publication.source == rtc.TrackSource.SOURCE_CAMERA)

    def _request_camera(self, publication, participant):
        if not self._stopping and self._is_camera(publication, participant):
            if self._track_sid in (None, publication.sid):
                publication.set_subscribed(True)

    def _register_events(self, room):
        @room.on("track_published")
        def track_published(publication, participant):
            self._request_camera(publication, participant)

        @room.on("track_subscribed")
        def track_subscribed(track, publication, participant):
            if self._stopping or not self._is_camera(publication, participant):
                return
            if self._track_sid == publication.sid:
                return
            if self._task is not None and not self._task.done():
                self._task.cancel()
            self._track_sid = publication.sid
            self._task = asyncio.create_task(self._receive(track, publication.sid))

        @room.on("track_unsubscribed")
        def track_unsubscribed(track, publication, participant):
            if publication.sid == self._track_sid:
                if self._task is not None:
                    self._task.cancel()
                self._track_sid = None
                self.buffer.clear()

        @room.on("track_unpublished")
        def track_unpublished(publication, participant):
            if publication.sid == self._track_sid:
                if self._task is not None:
                    self._task.cancel()
                self._track_sid = None
                self.buffer.clear()

        @room.on("reconnecting")
        def reconnecting():
            if self._stopping:
                return

            self.state = ConnectionState.RECONNECTING

            if self._task is not None:
                self._task.cancel()

            self._track_sid = None
            self.buffer.clear()

            logger.warning(
                "LiveKit reconnecting for session %s",
                self.session_id
            )

        @room.on("reconnected")
        def reconnected():
            if self._stopping:
                return

            self.state = ConnectionState.CONNECTED

            logger.info(
                "LiveKit reconnected for session %s",
                self.session_id
            )

            for participant in room.remote_participants.values():
                for publication in participant.track_publications.values():
                    self._request_camera(publication, participant)

        @room.on("disconnected")
        def disconnected(reason):
            if self._stopping:
                return

            self.state = ConnectionState.DISCONNECTED
            self.last_error_category = "LiveKitDisconnected"

            if self._task is not None:
                self._task.cancel()

            self._track_sid = None
            self.buffer.clear()

            logger.warning(
                "LiveKit disconnected for session %s",
                self.session_id
            )

    async def _receive(self, track, track_sid):
        stream = rtc.VideoStream(track)
        self._stream = stream
        loop = asyncio.get_running_loop()
        last_accepted = float("-inf")
        try:
            async for event in stream:
                if self._stopping or track_sid != self._track_sid:
                    break
                now = loop.time()
                if now - last_accepted < self._min_interval:
                    continue
                try:
                    image = to_bgr(event.frame)
                    received = datetime.now(timezone.utc)
                    candidate = FrameCandidate(
                        session_id=self.session_id, received_at=received,
                        image=image, width=image.shape[1], height=image.shape[0],
                        source_participant=self.camera_identity, track_sid=track_sid,
                    )
                    await self.buffer.put(candidate)
                    self.frames_received += 1
                    self.last_received_at = received
                    last_accepted = now
                except (ValueError, TypeError) as exc:
                    self.last_error_category = type(exc).__name__
                    logger.warning("Discarding invalid camera frame for session %s", self.session_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.last_error_category = type(exc).__name__
            logger.error("Camera frame reception failed: %s", type(exc).__name__)
        finally:
            await stream.aclose()
            if self._stream is stream:
                self._stream = None


    async def connect_with_retry(
        self,
        token_provider,
        max_attempts=3,
        initial_delay=1.0,
        max_delay=8.0,
    ):
        """Connect with bounded retries and trusted credential refresh."""
        if not callable(token_provider):
            raise TypeError("token_provider must be callable")
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if initial_delay <= 0 or max_delay < initial_delay:
            raise ValueError("Invalid retry delay settings")

        for attempt in range(1, max_attempts + 1):
            if self._stopping or self._stop_event.is_set():
                raise asyncio.CancelledError()

            try:
                token = await token_provider()
                await self.connect(token)
                return

            except (PermissionError, ValueError, TypeError):
                raise

            except (rtc.ConnectError, ConnectionError, OSError, TimeoutError):
                if self._stopping or self._stop_event.is_set():
                    raise asyncio.CancelledError()

                if attempt == max_attempts:
                    self.state = ConnectionState.FAILED
                    raise

                delay = min(
                    initial_delay * (2 ** (attempt - 1)),
                    max_delay,
                )

                logger.warning(
                    "LiveKit connection attempt %d/%d failed for session %s",
                    attempt,
                    max_attempts,
                    self.session_id,
                )

                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=delay,
                    )
                    raise asyncio.CancelledError()
                except asyncio.TimeoutError:
                    pass


    async def disconnect(self):
        self._stopping = True
        self._stop_event.set()

        async with self._connect_lock:
            if self.state == ConnectionState.STOPPED:
                return
            self._stopping = True
            task = self._task
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            self._task = None
            self._track_sid = None
            if self.room is not None:
                await self.room.disconnect()
                self.room = None
            self.buffer.close()
            self.state = ConnectionState.STOPPED
            logger.info("Vision subscriber stopped for session %s", self.session_id)
