import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest
from livekit import rtc

from vision.ingestion.frame_buffer import FrameBuffer
from vision.ingestion.livekit_subscriber import LiveKitSubscriber, ConnectionState
from vision.storage.models import FrameCandidate


class FakeRoom:
    def __init__(self):
        self.handlers = {}
        self.remote_participants = {}

    def on(self, event):
        def register(callback):
            self.handlers[event] = callback
            return callback
        return register

    def emit(self, event, *args):
        return self.handlers[event](*args)


def make_subscriber():
    session_id = uuid4()
    buffer = FrameBuffer(max_size=3)

    subscriber = LiveKitSubscriber(
        session_id=session_id,
        buffer=buffer,
        server_url="ws://localhost:7880",
        participant_identity=f"vision_{session_id}",
    )

    room = FakeRoom()
    subscriber._register_events(room)
    subscriber.room = room
    subscriber.state = ConnectionState.CONNECTED

    return subscriber, room


def make_frame(session_id):
    return FrameCandidate(
        session_id=session_id,
        received_at=datetime.now(timezone.utc),
        image=np.zeros((10, 10, 3), dtype=np.uint8),
        width=10,
        height=10,
        source_participant=f"camera_{session_id}",
        track_sid="camera-track",
    )


@pytest.mark.asyncio
async def test_reconnecting_clears_stale_frames():
    subscriber, room = make_subscriber()
    subscriber._track_sid = "camera-track"

    await subscriber.buffer.put(make_frame(subscriber.session_id))
    await subscriber.buffer.put(make_frame(subscriber.session_id))

    assert subscriber.buffer.size == 2

    room.emit("reconnecting")

    assert subscriber.state == ConnectionState.RECONNECTING
    assert subscriber.buffer.size == 0
    assert subscriber.buffer.dropped_frames == 2
    assert subscriber._track_sid is None


@pytest.mark.asyncio
async def test_reconnected_requests_camera_subscription(monkeypatch):
    subscriber, room = make_subscriber()

    camera = SimpleNamespace(
        identity=f"camera_{subscriber.session_id}",
    )

    publication = SimpleNamespace(
        sid="camera-track",
        kind=rtc.TrackKind.KIND_VIDEO,
        source=rtc.TrackSource.SOURCE_CAMERA,
    )

    camera.track_publications = {"camera-track": publication}
    room.remote_participants = {"camera": camera}

    requested = []

    monkeypatch.setattr(
        subscriber,
        "_request_camera",
        lambda pub, participant: requested.append(
            (pub.sid, participant.identity)
        ),
    )

    subscriber.state = ConnectionState.RECONNECTING
    room.emit("reconnected")

    assert subscriber.state == ConnectionState.CONNECTED
    assert requested == [
        ("camera-track", f"camera_{subscriber.session_id}")
    ]


@pytest.mark.asyncio
async def test_track_unpublished_clears_buffer():
    subscriber, room = make_subscriber()
    subscriber._track_sid = "camera-track"

    await subscriber.buffer.put(make_frame(subscriber.session_id))

    publication = SimpleNamespace(sid="camera-track")
    participant = SimpleNamespace(identity=subscriber.camera_identity)

    room.emit("track_unpublished", publication, participant)

    assert subscriber._track_sid is None
    assert subscriber.buffer.size == 0


@pytest.mark.asyncio
async def test_track_unsubscribed_clears_buffer():
    subscriber, room = make_subscriber()
    subscriber._track_sid = "camera-track"

    await subscriber.buffer.put(make_frame(subscriber.session_id))

    publication = SimpleNamespace(sid="camera-track")
    participant = SimpleNamespace(identity=subscriber.camera_identity)

    room.emit("track_unsubscribed", None, publication, participant)

    assert subscriber._track_sid is None
    assert subscriber.buffer.size == 0


@pytest.mark.asyncio
async def test_disconnected_clears_buffer_and_reports_error():
    subscriber, room = make_subscriber()
    subscriber._track_sid = "camera-track"

    await subscriber.buffer.put(make_frame(subscriber.session_id))

    room.emit("disconnected", "synthetic-network-failure")

    assert subscriber.state == ConnectionState.DISCONNECTED
    assert subscriber._track_sid is None
    assert subscriber.buffer.size == 0
    assert subscriber.last_error_category == "LiveKitDisconnected"


@pytest.mark.asyncio
async def test_reconnecting_cancels_active_receiver():
    subscriber, room = make_subscriber()
    subscriber._track_sid = "camera-track"

    async def fake_receiver():
        await asyncio.Event().wait()

    task = asyncio.create_task(fake_receiver())
    subscriber._task = task

    await asyncio.sleep(0)
    room.emit("reconnecting")
    await asyncio.gather(task, return_exceptions=True)

    assert task.cancelled()
    assert subscriber._track_sid is None
