"""Cross-environment transport and real M2 lifecycle checks; no network."""

import os
from pathlib import Path
import subprocess
import time

import pytest

from backend.app.services.worker_protocol import WorkerControlCommand
from backend.app.services.worker_transport import WorkerPipe
from test_vision_worker_adapter import command


@pytest.fixture
def worker_python():
    configured = os.environ.get("WORKER_TEST_PYTHON")
    executable = (
        Path(configured) if configured else
        Path(os.environ["LOCALAPPDATA"])
        / "VISIONASSIST" / "worker-venv" / "Scripts" / "python.exe"
    )
    if not executable.is_file():
        pytest.skip(
            "Set WORKER_TEST_PYTHON to an existing environment with "
            "backend/requirements-worker.txt installed."
        )
    return executable


def test_private_adapter_round_trip_across_environments(worker_python):
    source = """
import asyncio
import sys
from backend.app.services.vision_worker_adapter import serve
from backend.tests.test_vision_worker_adapter import FakeWorker

asyncio.run(serve(
    sys.stdin.buffer,
    sys.stdout.buffer,
    factory=lambda command: FakeWorker(),
))
"""
    pipe = WorkerPipe(
        [str(worker_python), "-c", source],
        cwd=Path.cwd(),
        timeout=10,
    )
    start = command()
    try:
        reply = pipe.request(start)
        assert reply.state == "starting"
        assert start.access_token.get_secret_value() not in reply.model_dump_json()

        deadline = time.monotonic() + 5
        while True:
            reply = pipe.request(WorkerControlCommand(
                action="status", session_id=start.session_id,
            ))
            if reply.state == "ready" or time.monotonic() >= deadline:
                break
            time.sleep(0.02)

        assert reply.state == "ready"
        assert reply.camera_frame_received is False
        assert reply.processed_frame_count == 0

        reply = pipe.request(WorkerControlCommand(
            action="stop", session_id=start.session_id,
        ))
        assert reply.state == "stopped"
        assert reply.cleanup_complete is True
        assert pipe.process.wait(timeout=5) == 0
    finally:
        pipe.close()


def test_real_m2_worker_lifecycle_without_network(worker_python):
    source = """
import asyncio
from types import SimpleNamespace
from vision.worker import VisionWorker

async def verify():
    settings = SimpleNamespace(
        max_queue_size=2,
        sampling_fps=1.0,
        livekit_url="ws://localhost:7880",
    )
    worker = VisionWorker(settings)
    await worker.start()
    assert worker.state.value == "running"
    assert worker.get_health()["frames_received"] == 0
    await worker.stop()
    await worker.stop()
    assert worker.state.value == "stopped"
    assert worker.subscriber is None
    assert worker.buffer.is_closed
    assert worker.buffer.size == 0

asyncio.run(verify())
"""
    result = subprocess.run(
        [str(worker_python), "-c", source],
        cwd=Path.cwd(),
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0, "Real M2 worker lifecycle check failed."
