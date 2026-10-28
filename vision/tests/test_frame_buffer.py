from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pytest

from vision.ingestion.frame_buffer import FrameBuffer
from vision.storage.models import FrameCandidate


def make_frame():
    image = np.zeros((10, 10, 3), dtype=np.uint8)

    return FrameCandidate(
        session_id=uuid4(),
        received_at=datetime.now(timezone.utc),
        image=image,
        width=10,
        height=10,
        source_participant="test-user",
        track_sid="test-track",
    )


@pytest.mark.asyncio
async def test_add_and_get_frame():
    buffer = FrameBuffer(max_size=3)
    frame = make_frame()

    await buffer.put(frame)
    result = await buffer.get()

    assert result is frame
    assert buffer.size == 0

    buffer.task_done()


@pytest.mark.asyncio
async def test_buffer_drops_oldest_frame():
    buffer = FrameBuffer(max_size=2)

    first = make_frame()
    second = make_frame()
    third = make_frame()

    await buffer.put(first)
    await buffer.put(second)
    await buffer.put(third)

    assert buffer.size == 2
    assert buffer.dropped_frames == 1

    result = await buffer.get()
    assert result is second
    buffer.task_done()

    result = await buffer.get()
    assert result is third
    buffer.task_done()


@pytest.mark.asyncio
async def test_closed_buffer_rejects_frames():
    buffer = FrameBuffer(max_size=2)
    buffer.close()

    with pytest.raises(RuntimeError):
        await buffer.put(make_frame())


@pytest.mark.asyncio
async def test_closed_empty_buffer_rejects_get():
    buffer = FrameBuffer(max_size=2)
    buffer.close()

    with pytest.raises(RuntimeError):
        await buffer.get()


def test_invalid_buffer_capacity():
    with pytest.raises(ValueError):
        FrameBuffer(max_size=0)


@pytest.mark.asyncio
async def test_buffer_rejects_invalid_objects():
    buffer = FrameBuffer(max_size=2)

    with pytest.raises(TypeError):
        await buffer.put("not a frame")


@pytest.mark.asyncio
async def test_close_wakes_waiting_consumer():
    import asyncio

    buffer = FrameBuffer(max_size=2)
    waiter = asyncio.create_task(buffer.get())
    await asyncio.sleep(0)
    buffer.close()
    with pytest.raises(RuntimeError, match="closed"):
        await asyncio.wait_for(waiter, timeout=1)


@pytest.mark.asyncio
async def test_cancelled_consumer_does_not_steal_next_frame():
    import asyncio

    buffer = FrameBuffer(max_size=2)
    waiter = asyncio.create_task(buffer.get())
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    frame = make_frame()
    await buffer.put(frame)
    assert await asyncio.wait_for(buffer.get(), timeout=1) is frame
    buffer.task_done()
