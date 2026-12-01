"""Task 18: unit tests that never require a running LiveKit server."""
from datetime import datetime, timezone
from uuid import uuid4
from types import SimpleNamespace

import numpy as np
import pytest
from livekit import rtc

from vision.ingestion.frame_buffer import FrameBuffer
from vision.ingestion.livekit_subscriber import (
    ConnectionState,
    LiveKitSubscriber,
    to_bgr,
)


def subscriber(session_id=None, **kwargs):
    session_id = session_id or uuid4()
    return LiveKitSubscriber(
        session_id=session_id,
        buffer=FrameBuffer(30),
        server_url="ws://127.0.0.1:7880",
        participant_identity=f"vision_{session_id}",
        **kwargs,
    )


def test_initial_state_and_health():
    s = subscriber()
    health = s.get_health()
    assert s.state == ConnectionState.DISCONNECTED
    assert health["session_id"] == str(s.session_id)
    assert health["room_name"] == f"visionassist_{s.session_id}"
    assert health["queue_depth"] == 0
    assert health["frames_received"] == 0
    assert datetime.fromisoformat(health["started_at"]).utcoffset().total_seconds() == 0


def test_invalid_session_configuration():
    with pytest.raises(ValueError, match="Room"):
        subscriber(room_name="wrong-room")
    with pytest.raises(ValueError, match="server URL"):
        LiveKitSubscriber(uuid4(), FrameBuffer(30), "https://example.com", "vision_test")


@pytest.mark.asyncio
async def test_rejects_missing_token_without_connecting():
    s = subscriber()
    with pytest.raises(ValueError, match="token"):
        await s.connect("  ")
    assert s.room is None
    assert s.state == ConnectionState.DISCONNECTED


def test_rgb_to_bgr_channels_and_shape():
    rgba = np.zeros((2, 3, 4), dtype=np.uint8)
    rgba[:, :, :] = [255, 10, 20, 255]  # R, G, B, A
    frame = rtc.VideoFrame(3, 2, rtc.VideoBufferType.RGBA, rgba.tobytes())
    image = to_bgr(frame)
    assert image.shape == (2, 3, 3)
    assert image.dtype == np.uint8
    assert image.flags.c_contiguous
    assert image[0, 0].tolist() == [20, 10, 255]
    image[0, 0] = 0  # owns memory; safe for later processing


def test_camera_filter_only_accepts_correct_video_source():
    s = subscriber()
    camera = SimpleNamespace(identity=s.camera_identity)
    stranger = SimpleNamespace(identity="camera_other-session")
    video = SimpleNamespace(kind=rtc.TrackKind.KIND_VIDEO, source=rtc.TrackSource.SOURCE_CAMERA)
    audio = SimpleNamespace(kind=rtc.TrackKind.KIND_AUDIO, source=rtc.TrackSource.SOURCE_MICROPHONE)
    screen = SimpleNamespace(kind=rtc.TrackKind.KIND_VIDEO, source=rtc.TrackSource.SOURCE_SCREENSHARE)
    assert s._is_camera(video, camera)
    assert not s._is_camera(audio, camera)
    assert not s._is_camera(screen, camera)
    assert not s._is_camera(video, stranger)


@pytest.mark.asyncio
async def test_disconnect_without_connection_is_idempotent_and_closes_buffer():
    s = subscriber()
    await s.disconnect()
    await s.disconnect()
    assert s.state == ConnectionState.STOPPED
    assert s.buffer.is_closed
    with pytest.raises(RuntimeError):
        await s.connect("not-a-real-token")
