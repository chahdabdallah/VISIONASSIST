"""Extra lifecycle/race tests for Issue 18; synthetic, no server required."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest
from livekit import rtc

from vision.ingestion.frame_buffer import FrameBuffer
from vision.ingestion.livekit_subscriber import ConnectionState, LiveKitSubscriber
from vision.storage.models import FrameCandidate


class MockRoom:
    def __init__(self):
        self.handlers = {}
        self.remote_participants = {}

    def on(self, event):
        def register(callback):
            self.handlers[event] = callback
            return callback
        return register

    async def disconnect(self):
        pass

    def emit(self, name, *args):
        return self.handlers[name](*args)


def subscriber_with_room():
    session_id = uuid4()
    sub = LiveKitSubscriber(session_id, FrameBuffer(3), "ws://localhost:7880", f"vision_{session_id}")
    room = MockRoom()
    sub._register_events(room)
    sub.room = room
    sub.state = ConnectionState.CONNECTED
    return sub, room


def candidate(session_id):
    return FrameCandidate(session_id=session_id, received_at=datetime.now(timezone.utc),
                          image=np.zeros((4, 4, 3), dtype=np.uint8), width=4, height=4,
                          source_participant=f"camera_{session_id}", track_sid="t")


@pytest.mark.asyncio
async def test_disconnected_schedules_only_one_recovery(monkeypatch):
    sub, room = subscriber_with_room()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def fake_recover():
        entered.set()
        await release.wait()

    monkeypatch.setattr(sub, "_recover_terminal", fake_recover)

    async def token_provider():
        return "test-only"

    sub.set_token_provider(token_provider)
    room.emit("disconnected", "network")
    await entered.wait()
    first = sub._recovery_task
    room.emit("disconnected", "network-again")
    assert first is sub._recovery_task
    release.set()
    await asyncio.gather(first)
    await sub.disconnect()


@pytest.mark.asyncio
async def test_stop_cancels_pending_recovery(monkeypatch):
    sub, room = subscriber_with_room()
    entered = asyncio.Event()

    async def fake_recover():
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(sub, "_recover_terminal", fake_recover)
    sub.set_token_provider(lambda: None)
    room.emit("disconnected", "network")
    await entered.wait()
    task = sub._recovery_task
    await sub.disconnect()
    assert task.done()
    assert sub.state == ConnectionState.STOPPED
    assert sub.buffer.is_closed


@pytest.mark.asyncio
async def test_camera_publisher_leaving_clears_queue():
    sub, room = subscriber_with_room()
    sub._track_sid = "t"
    await sub.buffer.put(candidate(sub.session_id))
    room.emit("participant_disconnected", SimpleNamespace(identity=sub.camera_identity))
    assert sub._track_sid is None
    assert sub.buffer.size == 0
    await sub.disconnect()


@pytest.mark.asyncio
async def test_track_replace_increments_receiver_generation(monkeypatch):
    sub, room = subscriber_with_room()
    started = asyncio.Event()

    async def fake_receive(track, sid, generation=None):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(sub, "_receive", fake_receive)
    participant = SimpleNamespace(identity=sub.camera_identity)
    pub1 = SimpleNamespace(sid="old", kind=rtc.TrackKind.KIND_VIDEO, source=rtc.TrackSource.SOURCE_CAMERA)
    pub2 = SimpleNamespace(sid="new", kind=rtc.TrackKind.KIND_VIDEO, source=rtc.TrackSource.SOURCE_CAMERA)
    room.emit("track_subscribed", object(), pub1, participant)
    await started.wait()
    old_task = sub._task
    room.emit("track_unpublished", pub1, participant)
    room.emit("track_subscribed", object(), pub2, participant)
    assert old_task is not sub._task
    assert sub._track_sid == "new"
    assert sub._generation == 3
    await sub.disconnect()
    assert old_task.done()


def test_cli_file_is_import_safe():
    from vision.scripts import livekit_ingestion_cli
    assert callable(livekit_ingestion_cli.main)
