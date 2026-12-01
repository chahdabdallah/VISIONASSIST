import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.services.worker_protocol import (
    WorkerControlCommand,
    WorkerStartCommand,
)
from backend.app.services.worker_transport import (
    WorkerPipe,
    WorkerTransportError,
    WorkerTransportTimeout,
)


SESSION_ID = uuid.UUID("55555555-5555-4555-8555-555555555555")
TOKEN = "pipe-test-room-token"

FAKE_WORKER = r"""
import json
import os
import sys
import time
import uuid

mode = sys.argv[1]
started = False
delayed_once = False

for line in sys.stdin:
    command = json.loads(line)

    if mode == "hang":
        time.sleep(60)
    if mode == "delayed_once" and not delayed_once:
        delayed_once = True
        time.sleep(0.35)
    if mode == "exit":
        sys.exit(1)
    if mode == "malformed":
        print("not-json", flush=True)
        continue
    if mode == "oversized":
        print("x" * 70000, flush=True)
        continue

    state = "ready" if started else "starting"
    cleanup = False

    if command["action"] == "start":
        started = command["access_token"] == "pipe-test-room-token"
        state = "ready" if started else "error"

    if mode == "environment":
        blocked = ("LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "AUTH_JWT_SECRET")
        if any(os.environ.get(key) for key in blocked):
            state = "error"

    if command["action"] == "stop":
        state = "stopped"
        cleanup = True

    reply = {
        "request_id": command["request_id"],
        "session_id": command["session_id"],
        "state": state,
        "cleanup_complete": cleanup,
    }
    if mode == "wrong_session":
        reply["session_id"] = str(uuid.uuid4())
    if mode == "wrong_request":
        reply["request_id"] = str(uuid.uuid4())

    print(json.dumps(reply), flush=True)
"""


@pytest.fixture
def worker_factory(tmp_path):
    script = tmp_path / "fake_worker.py"
    script.write_text(FAKE_WORKER, encoding="utf-8")

    def create(mode="normal", timeout=3):
        return WorkerPipe(
            [sys.executable, "-u", str(script), mode],
            cwd=tmp_path,
            timeout=timeout,
        )

    return create


def start_command():
    return WorkerStartCommand(
        session_id=SESSION_ID,
        room_name=f"visionassist_{SESSION_ID}",
        participant_identity=f"vision_{SESSION_ID}",
        livekit_url="ws://localhost:7880",
        access_token=TOKEN,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )


def control(action):
    return WorkerControlCommand(action=action, session_id=SESSION_ID)


def test_start_status_stop_delivery(worker_factory):
    with worker_factory() as pipe:
        assert pipe.request(start_command()).state == "ready"
        assert pipe.request(control("status")).state == "ready"
        stopped = pipe.request(control("stop"))
        assert stopped.state == "stopped"
        assert stopped.cleanup_complete is True

    assert pipe.process.poll() is not None


def test_token_is_redacted_outside_private_wire():
    command = start_command()
    assert TOKEN not in repr(command)
    assert TOKEN not in command.model_dump_json()
    assert TOKEN in command.to_private_wire()


def test_backend_signing_secrets_not_inherited(worker_factory, monkeypatch):
    for name in ("LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "AUTH_JWT_SECRET"):
        monkeypatch.setenv(name, "must-not-reach-child")

    with worker_factory("environment") as pipe:
        assert pipe.request(start_command()).state == "ready"


@pytest.mark.parametrize("mode", [
    "wrong_session", "wrong_request", "malformed", "exit", "oversized",
])
def test_invalid_reply_stops_child(worker_factory, mode, caplog):
    with worker_factory(mode) as pipe:
        with pytest.raises(WorkerTransportError):
            pipe.request(start_command())
        assert pipe.process.poll() is not None

    assert TOKEN not in caplog.text


def test_timeout_keeps_live_child_for_later_recovery(worker_factory):
    with worker_factory("delayed_once", timeout=0.1) as pipe:
        start = time.monotonic()
        with pytest.raises(WorkerTransportTimeout):
            pipe.request(start_command())
        assert time.monotonic() - start < 8
        assert pipe.process.poll() is None

        # The delayed reply must be consumed without being mistaken for the
        # next request. A busy inference job therefore cannot kill or poison
        # the live vision worker.
        pipe.timeout = 1
        assert pipe.request(control("status")).state == "ready"


def test_close_is_repeatable(worker_factory):
    pipe = worker_factory()
    pipe.close()
    pipe.close()
    assert pipe.process.poll() is not None


def test_request_after_close_rejected(worker_factory):
    pipe = worker_factory()
    pipe.close()
    with pytest.raises(WorkerTransportError):
        pipe.request(control("status"))
