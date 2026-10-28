from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pytest

from vision.ingestion.frame_buffer import FrameBuffer
from vision.storage.models import FrameCandidate


def make_frame(session_id=None):
    image = np.zeros((100, 100, 3), dtype=np.uint8)

    return FrameCandidate(
        session_id=session_id or uuid4(),
        received_at=datetime.now(timezone.utc),
        image=image,
        width=100,
        height=100,
        source_participant="camera_test",
        track_sid="track_test",
    )


@pytest.mark.asyncio
async def test_clear_removes_queued_frames():
    buffer = FrameBuffer(max_size=3)
    session_id = uuid4()

    await buffer.put(make_frame(session_id))
    await buffer.put(make_frame(session_id))

    assert buffer.size == 2

    removed = buffer.clear()

    assert removed == 2
    assert buffer.size == 0
    assert buffer.dropped_frames == 2


@pytest.mark.asyncio
async def test_buffer_accepts_new_frames_after_clear():
    buffer = FrameBuffer(max_size=3)
    session_id = uuid4()

    await buffer.put(make_frame(session_id))
    buffer.clear()

    await buffer.put(make_frame(session_id))

    assert buffer.size == 1
    assert not buffer.is_closed


def test_clearing_empty_buffer_is_safe():
    buffer = FrameBuffer(max_size=3)

    assert buffer.clear() == 0
    assert buffer.size == 0
    assert buffer.dropped_frames == 0
