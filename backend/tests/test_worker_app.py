import json
import sys
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.tests.test_auth_api import auth_client
from backend.tests.test_session_api import KEY, SECRET, headers
from backend.tests.test_worker_transport import FAKE_WORKER, start_command
from backend.app.api.sessions import get_token_issuer
from backend.app.main import app
from backend.app.services.livekit_tokens import issue_room_credential


@pytest.fixture
def configured_worker(monkeypatch, tmp_path):
    # This fake accepts the real test JWT; it performs no video processing.
    old = 'started = command["access_token"] == "pipe-test-room-token"'
    assert FAKE_WORKER.count(old) == 1
    program = FAKE_WORKER.replace(
        old,
        'started = bool(command.get("access_token"))',
    )

    script = tmp_path / "app_fake_worker.py"
    script.write_text(program, encoding="utf-8")

    monkeypatch.setenv(
        "WORKER_COMMAND",
        json.dumps([sys.executable, "-u", str(script), "normal"]),
    )
    monkeypatch.setenv("WORKER_CONTROL_TIMEOUT_SECONDS", "3")
    monkeypatch.setenv("SESSION_CLEANUP_RETRY_ENABLED", "false")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    return script


@pytest.fixture
def worker_app(configured_worker, auth_client):
    def issuer():
        def issue(session_id, role):
            return issue_room_credential(
                session_id, role, api_key=KEY, api_secret=SECRET,
            )
        return issue

    app.dependency_overrides[get_token_issuer] = issuer
    try:
        yield auth_client, app.state.worker_coordinator
    finally:
        app.dependency_overrides.pop(get_token_issuer, None)


def test_api_controls_real_fake_subprocess(worker_app):
    client, coordinator = worker_app

    created = client.post(
        "/api/v1/sessions",
        json={"language": "en"},
        headers=headers(),
    )
    assert created.status_code == 201
    session_id = uuid.UUID(created.json()["session_id"])
    pipe = coordinator._workers[session_id][0]
    assert pipe.process.poll() is None

    status = client.get(
        f"/api/v1/sessions/{session_id}/status",
        headers=headers(),
    )
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "created"
    assert body["vision_worker"]["state"] == "ready"
    assert body["stream"]["state"] == "unavailable"
    assert body["ai_service"]["state"] == "unavailable"

    stopped = client.post(
        f"/api/v1/sessions/{session_id}/stop",
        headers=headers(),
    )
    assert stopped.status_code == 200
    # Room termination is not connected yet.
    assert stopped.json()["status"] == "stopping"
    assert pipe.process.poll() is not None

    denied = client.post(
        f"/api/v1/sessions/{session_id}/viewer-token",
        headers=headers(),
    )
    assert denied.status_code == 409


def test_api_repeated_stop_keeps_same_timestamp(worker_app):
    client, coordinator = worker_app
    created = client.post(
        "/api/v1/sessions",
        json={"language": "fr"},
        headers=headers(),
    )
    assert created.status_code == 201
    session_id = created.json()["session_id"]

    first = client.post(
        f"/api/v1/sessions/{session_id}/stop", headers=headers(),
    )
    second = client.post(
        f"/api/v1/sessions/{session_id}/stop", headers=headers(),
    )
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()


def test_application_shutdown_terminates_child(configured_worker):
    with TestClient(app):
        coordinator = app.state.worker_coordinator
        command = start_command()
        assert coordinator.start(command).state == "ready"
        pipe = coordinator._workers[command.session_id][0]
        assert pipe.process.poll() is None

    assert pipe.process.poll() is not None
    assert app.state.worker_coordinator is None
