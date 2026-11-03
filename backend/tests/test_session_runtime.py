import uuid
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.services.session_runtime import CoordinatorObserver, StreamStatus
from backend.app.services.worker_protocol import WorkerReply


SESSION_ID = uuid.UUID("77777777-7777-4777-8777-777777777777")
ROOM = f"visionassist_{SESSION_ID}"


@pytest.fixture
def runtime_setup():
    class Worker:
        fail = False

        def __init__(self):
            self.reply = WorkerReply(
                request_id=uuid.uuid4(),
                session_id=SESSION_ID,
                state="processing",
                camera_frame_received=True,
                camera_publisher_identity=f"camera_{SESSION_ID}",
                last_received_at=datetime.now(timezone.utc),
            )

        def status(self, session_id):
            if self.fail:
                raise RuntimeError("Test worker failure")
            return self.reply

    class RoomAdmin:
        fail = False

        def camera_publication(self, session_id, room_name):
            assert session_id == SESSION_ID
            assert room_name == ROOM
            if self.fail:
                raise RuntimeError("Test server failure")
            return StreamStatus(state="connected", camera_publishing=True)

    worker = Worker()
    admin = RoomAdmin()
    return CoordinatorObserver(worker, admin), worker, admin


def test_fresh_expected_camera_is_usable(runtime_setup):
    observer, _, _ = runtime_setup
    result = observer.observe(SESSION_ID, ROOM)
    assert result.usable_camera_video is True
    assert result.stream.state == "connected"
    assert result.vision_worker.state == "processing"
    assert result.ai_service.state == "unavailable"


def test_publication_alone_is_not_usable(runtime_setup):
    _, _, admin = runtime_setup
    result = CoordinatorObserver(None, admin).observe(SESSION_ID, ROOM)
    assert result.stream.camera_publishing is True
    assert result.usable_camera_video is False


def test_worker_frame_alone_is_not_usable(runtime_setup):
    _, worker, _ = runtime_setup
    result = CoordinatorObserver(worker).observe(SESSION_ID, ROOM)
    assert result.vision_worker.state == "processing"
    assert result.usable_camera_video is False


def test_no_adapters_reports_unknown():
    result = CoordinatorObserver(None).observe(SESSION_ID, ROOM)
    assert result.stream.state == "unavailable"
    assert result.vision_worker.state == "unavailable"
    assert result.usable_camera_video is False


@pytest.mark.parametrize("case", [
    "no_frame", "wrong_publisher", "stale", "future",
    "naive_time", "missing_time", "worker_error",
])
def test_unverified_frames_cannot_activate(runtime_setup, case):
    observer, worker, _ = runtime_setup
    changes = {
        "no_frame": {"camera_frame_received": False},
        "wrong_publisher": {"camera_publisher_identity": "unrelated_camera"},
        "stale": {
            "last_received_at": datetime.now(timezone.utc) - timedelta(seconds=60),
        },
        "future": {
            "last_received_at": datetime.now(timezone.utc) + timedelta(seconds=60),
        },
        "naive_time": {"last_received_at": datetime.now()},
        "missing_time": {"last_received_at": None},
        "worker_error": {"state": "error"},
    }[case]
    worker.reply = worker.reply.model_copy(update=changes)
    assert observer.observe(SESSION_ID, ROOM).usable_camera_video is False


def test_wrong_session_worker_observation_is_rejected(runtime_setup):
    observer, worker, _ = runtime_setup
    worker.reply = worker.reply.model_copy(
        update={"session_id": uuid.uuid4()}
    )
    result = observer.observe(SESSION_ID, ROOM)
    assert result.stream.state == "connected"
    assert result.vision_worker.state == "unavailable"
    assert result.usable_camera_video is False


def test_room_failure_does_not_hide_worker_health(runtime_setup):
    observer, _, admin = runtime_setup
    admin.fail = True
    result = observer.observe(SESSION_ID, ROOM)
    assert result.stream.state == "unavailable"
    assert result.vision_worker.state == "processing"
    assert result.usable_camera_video is False


def test_worker_failure_does_not_hide_camera_publication(runtime_setup):
    observer, worker, _ = runtime_setup
    worker.fail = True
    result = observer.observe(SESSION_ID, ROOM)
    assert result.stream.state == "connected"
    assert result.vision_worker.state == "unavailable"
    assert result.usable_camera_video is False
