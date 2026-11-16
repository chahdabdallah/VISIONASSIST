"""Subscribe to an authorized LiveKit phone camera track (no token issuance).

Member 3 supplies a session-bound, subscribe-only credential. This module is
intentionally independent of database, OCR and FastAPI components.
"""
import asyncio
import logging
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID
from collections.abc import Awaitable, Callable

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
        self._recovery_task = None
        self._token_provider = None
        self._recovery_max_attempts = 3
        self._generation = 0
        self._receiver_tasks = set()
        self._min_interval = 1.0 / frame_rate_limit
        self.frames_received = 0
        self.last_received_at = None
        self.last_frame_size = None
        self._publication = None
        self._last_quality_request = float("-inf")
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
                if self._stopping:
                    raise RuntimeError("Session stopped during connection")
                self.state = ConnectionState.CONNECTED
                for participant in room.remote_participants.values():
                    for publication in participant.track_publications.values():
                        self._request_camera(publication, participant)
                logger.info("Vision subscriber connected to session %s", self.session_id)
            except Exception as exc:
                self.last_error_category = type(exc).__name__
                self.state = ConnectionState.FAILED
                try:
                    await room.disconnect()
                finally:
                    if self.room is room:
                        self.room = None
                raise

    def _is_camera(self, publication, participant) -> bool:
        return (participant.identity == self.camera_identity
                and publication.kind == rtc.TrackKind.KIND_VIDEO
                and publication.source == rtc.TrackSource.SOURCE_CAMERA)

    def _request_camera(self, publication, participant):
        if not self._stopping and self._is_camera(publication, participant):
            if self._track_sid in (None, publication.sid):
                if not getattr(publication, "subscribed", False):
                    publication.set_subscribed(True)

    # Below this many pixels (e.g. LiveKit's 320x180 simulcast layer) OCR and
    # object detection find nothing; keep asking the SFU for the full layer.
    MIN_ANALYSIS_PIXELS = 640 * 360
    QUALITY_RETRY_SECONDS = 5.0

    def _request_high_quality(self, publication):
        if publication is None or not getattr(publication, "simulcasted", False):
            return False
        try:
            publication.set_video_quality(rtc.VideoQuality.VIDEO_QUALITY_HIGH)
            return True
        except (AttributeError, ValueError, RuntimeError):
            logger.warning(
                "Could not request high-quality camera video for session %s",
                self.session_id,
            )
            return False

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
            # LiveKit simulcast subscribers may default to the lowest layer.
            # That layer can be too small for useful OCR/object recognition.
            # Request the best published layer where the phone provides one.
            self._publication = publication
            self._request_high_quality(publication)
            if self._task is not None and not self._task.done():
                self._task.cancel()
                self.buffer.clear()
            self._generation += 1
            generation = self._generation
            self._track_sid = publication.sid
            task = asyncio.create_task(self._receive(track, publication.sid, generation))
            self._task = task
            self._receiver_tasks.add(task)
            task.add_done_callback(self._receiver_tasks.discard)

        @room.on("track_unsubscribed")
        def track_unsubscribed(track, publication, participant):
            if publication.sid == self._track_sid:
                if self._task is not None:
                    self._task.cancel()
                self._generation += 1
                self._track_sid = None
                self.buffer.clear()

        @room.on("track_unpublished")
        def track_unpublished(publication, participant):
            if publication.sid == self._track_sid:
                if self._task is not None:
                    self._task.cancel()
                self._generation += 1
                self._track_sid = None
                self.buffer.clear()

        @room.on("reconnecting")
        def reconnecting():
            if not self._stopping:
                self.state = ConnectionState.RECONNECTING
                self._generation += 1
                if self._task is not None:
                    self._task.cancel()
                self._track_sid = None
                self.buffer.clear()

        @room.on("reconnected")
        def reconnected():
            if not self._stopping:
                if self._stopping:
                    raise RuntimeError("Session stopped during connection")
                self.state = ConnectionState.CONNECTED
                for participant in room.remote_participants.values():
                    for publication in participant.track_publications.values():
                        self._request_camera(publication, participant)

        @room.on("disconnected")
        def disconnected(reason):
            if not self._stopping:
                self.state = ConnectionState.DISCONNECTED
                self.last_error_category = "LiveKitDisconnected"
                if self._task is not None:
                    self._task.cancel()
                self._generation += 1
                self._track_sid = None
                self.buffer.clear()
                if self._token_provider is not None and self._recovery_task is None:
                    self._recovery_task = asyncio.create_task(self._recover_terminal())

        @room.on("participant_disconnected")
        def participant_disconnected(participant):
            if participant.identity == self.camera_identity:
                if self._task is not None:
                    self._task.cancel()
                self._generation += 1
                self._track_sid = None
                self.buffer.clear()

    async def _receive(self, track, track_sid, generation=None):
        if generation is None:
            generation = self._generation
        stream = rtc.VideoStream(track)
        self._stream = stream
        loop = asyncio.get_running_loop()
        last_accepted = float("-inf")
        try:
            async for event in stream:
                if (self._stopping or self.state not in (ConnectionState.CONNECTED, ConnectionState.CONNECTING)
                        or track_sid != self._track_sid or generation != self._generation):
                    break
                now = loop.time()
                if now - last_accepted < self._min_interval:
                    continue
                try:
                    image = to_bgr(event.frame)
                    received = datetime.now(timezone.utc)
                    size = (image.shape[1], image.shape[0])
                    if size != self.last_frame_size:
                        logger.info(
                            "Receiving %dx%d camera frames for session %s",
                            size[0], size[1], self.session_id,
                        )
                        self.last_frame_size = size
                    if (size[0] * size[1] < self.MIN_ANALYSIS_PIXELS
                            and now - self._last_quality_request >= self.QUALITY_RETRY_SECONDS):
                        self._last_quality_request = now
                        if self._request_high_quality(self._publication):
                            logger.info(
                                "Low-resolution layer received; re-requested high quality for session %s",
                                self.session_id,
                            )
                    candidate = FrameCandidate(
                        session_id=self.session_id, received_at=received,
                        image=image, width=image.shape[1], height=image.shape[0],
                        source_participant=self.camera_identity, track_sid=track_sid,
                    )
                    if (self._stopping or self.state not in (ConnectionState.CONNECTED, ConnectionState.CONNECTING)
                            or generation != self._generation or track_sid != self._track_sid):
                        break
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

    def set_token_provider(self, token_provider, max_attempts=3):
        """Trusted coordinator callback; never pass signing secrets to this class."""
        if not callable(token_provider):
            raise TypeError("token_provider must be callable")
        if not isinstance(max_attempts, int) or max_attempts < 1:
            raise ValueError("max_attempts must be a positive integer")
        self._token_provider = token_provider
        self._recovery_max_attempts = max_attempts

    async def connect_with_retry(self, token_provider, max_attempts=3,
                                 initial_delay=1.0, max_delay=8.0):
        if not callable(token_provider):
            raise TypeError("token_provider must be callable")
        if not isinstance(max_attempts, int) or max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if initial_delay <= 0 or max_delay < initial_delay:
            raise ValueError("Invalid retry delay settings")
        self.set_token_provider(token_provider, max_attempts)
        for attempt in range(max_attempts):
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
                if attempt == max_attempts - 1:
                    self.state = ConnectionState.FAILED
                    raise
                delay = min(initial_delay * (2 ** attempt), max_delay)
                logger.warning("LiveKit connection retry %s/%s for session %s",
                               attempt + 1, max_attempts, self.session_id)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                    raise asyncio.CancelledError()
                except asyncio.TimeoutError:
                    pass

    async def _recover_terminal(self):
        """One recovery loop per terminal disconnect; never reuse an expired token."""
        try:
            async with self._connect_lock:
                if self._stopping:
                    return
                old_room = self.room
                self.room = None
                if old_room is not None:
                    try:
                        await old_room.disconnect()
                    except Exception:
                        logger.warning("Old LiveKit room cleanup failed")
            if self._stopping:
                return
            self.state = ConnectionState.RECONNECTING
            await self.connect_with_retry(self._token_provider,
                                          max_attempts=self._recovery_max_attempts)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.last_error_category = type(exc).__name__
            if not self._stopping:
                self.state = ConnectionState.FAILED
            logger.error("LiveKit terminal recovery failed: %s", type(exc).__name__)
        finally:
            self._recovery_task = None

    async def disconnect(self):
        self._stopping = True
        self._stop_event.set()
        current_task = asyncio.current_task()
        recovery = self._recovery_task
        if recovery is not None and recovery is not current_task:
            recovery.cancel()
            await asyncio.gather(recovery, return_exceptions=True)
        async with self._connect_lock:
            if self.state == ConnectionState.STOPPED:
                return
            self._generation += 1
            task = self._task
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            if self._receiver_tasks:
                for running in tuple(self._receiver_tasks):
                    running.cancel()
                await asyncio.gather(*tuple(self._receiver_tasks), return_exceptions=True)
            self._task = None
            self._track_sid = None
            self.buffer.clear()
            if self.room is not None:
                await self.room.disconnect()
                self.room = None
            self.buffer.close()
            self.state = ConnectionState.STOPPED
            logger.info("Vision subscriber stopped for session %s", self.session_id)
