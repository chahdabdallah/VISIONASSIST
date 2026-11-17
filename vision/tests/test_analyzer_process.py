"""The analysis process is isolated: a hang or crash is killed and replaced."""
import sys
import time

import pytest

from vision.analysis.analyzer_process import (
    AnalyzerClient, AnalyzerTimeout, AnalyzerUnavailable,
)

FAKE_SERVER = r"""
import os, sys, time
reply = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
print("library noise on stdout must not break the protocol")
from vision.analysis.analyzer_process import serve

class Services:
    ocr = detector = object()
    def load(self):
        return {"ocr": "ready"}
    def handle(self, request):
        data = request.get("jpeg")
        if data == b"hang":
            time.sleep(600)
        if data == b"crash":
            os._exit(3)
        if data == b"error":
            raise ValueError("bad frame")
        return {"ok": True, "echo": data}

serve(None, sys.stdin.buffer, reply, services=Services())
"""


@pytest.fixture
def client():
    instance = AnalyzerClient(command=[sys.executable, "-c", FAKE_SERVER],
                              load_timeout=30, job_timeout=3)
    yield instance
    instance.close()


def test_jobs_round_trip(client):
    status = client.start()
    assert status["state"] == "ready" and status["ocr"] == "ready"
    assert client.analyse(b"one")["echo"] == b"one"
    assert client.analyse(b"two")["echo"] == b"two"


def test_hung_job_is_killed_and_process_replaced(client):
    client.start()
    started = time.monotonic()
    with pytest.raises(AnalyzerTimeout):
        client.analyse(b"hang")
    assert time.monotonic() - started < 10
    assert client.analyse(b"after")["echo"] == b"after"
    assert client.restarts == 1


def test_crashed_process_is_replaced(client):
    client.start()
    with pytest.raises(AnalyzerUnavailable):
        client.analyse(b"crash")
    assert client.analyse(b"again")["echo"] == b"again"


def test_job_error_is_reported_without_restart(client):
    client.start()
    reply = client.analyse(b"error")
    assert reply["ok"] is False and "bad frame" in reply["error"]
    assert client.analyse(b"fine")["ok"] is True
    assert client.restarts == 0
