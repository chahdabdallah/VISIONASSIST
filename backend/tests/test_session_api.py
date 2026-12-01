import uuid
from datetime import datetime

import jwt
import pytest
from sqlalchemy.exc import IntegrityError

from backend.tests.test_auth_api import (
    auth_client,
    USER_ID,
    OTHER_USER_ID,
    SESSION_ID,
)
from backend.app.api.sessions import get_token_issuer
from backend.app.core.security import create_access_token
from backend.app.main import app
from backend.app.models.identity import Session
from backend.app.services.livekit_tokens import issue_room_credential
from database.session import get_session


KEY = "session-api-test-key"
SECRET = "session-api-test-secret-not-for-real-use-123456"


@pytest.fixture
def session_client(auth_client):
    def issuer():
        def issue(session_id, role):
            return issue_room_credential(
                session_id, role, api_key=KEY, api_secret=SECRET,
            )
        return issue

    from backend.app.services.worker_coordinator import get_worker_coordinator
    from backend.app.services.worker_protocol import WorkerReply

    class FakeCoordinator:
        def __init__(self):
            self.starts = []

        def start(self, command):
            self.starts.append(command)
            return WorkerReply(
                request_id=command.request_id,
                session_id=command.session_id,
                state="ready",
            )

        def stop(self, session_id):
            return WorkerReply(
                request_id=uuid.uuid4(),
                session_id=session_id,
                state="stopped",
                cleanup_complete=True,
            )

    coordinator = FakeCoordinator()
    app.dependency_overrides[get_worker_coordinator] = lambda: coordinator

    app.dependency_overrides[get_token_issuer] = issuer
    try:
        yield auth_client
    finally:
        app.dependency_overrides.pop(get_token_issuer, None)
        app.dependency_overrides.pop(get_worker_coordinator, None)


def headers(user_id=USER_ID):
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def mutate_session(**changes):
    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        session = db.get(Session, SESSION_ID)
        for key, value in changes.items():
            setattr(session, key, value)
        db.commit()
    finally:
        generator.close()


@pytest.mark.parametrize("language", ["en", "fr"])
def test_create_matches_contract(session_client, language):
    response = session_client.post(
        "/api/v1/sessions",
        json={"language": language},
        headers=headers(),
    )
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {
        "session_id", "status", "language", "created_at", "livekit",
    }
    session_id = uuid.UUID(body["session_id"])
    assert body["status"] == "created"
    assert body["language"] == language
    assert datetime.fromisoformat(
        body["created_at"].replace("Z", "+00:00")
    ).utcoffset().total_seconds() == 0

    connection = body["livekit"]
    assert set(connection) == {
        "url", "room_name", "participant_identity", "access_token",
    }
    assert connection["room_name"] == f"visionassist_{session_id}"
    assert connection["participant_identity"] == f"camera_{session_id}"
    claims = jwt.decode(
        connection["access_token"], SECRET,
        algorithms=["HS256"], issuer=KEY,
    )
    assert claims["video"]["canPublish"] is True
    # The phone also hears the dashboard helper (voice call).
    assert claims["video"]["canSubscribe"] is True
    assert claims["video"]["canPublishSources"] == ["camera", "microphone"]
    assert SECRET not in response.text

    lookup = session_client.get(
        f"/api/v1/sessions/{session_id}", headers=headers(),
    )
    assert lookup.status_code == 200
    assert lookup.json()["user_id"] == str(USER_ID)

    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        assert db.get(Session, session_id).language == language
    finally:
        generator.close()


def test_creation_requires_auth(session_client):
    response = session_client.post(
        "/api/v1/sessions", json={"language": "en"},
    )
    assert response.status_code == 401


@pytest.mark.parametrize("payload", [
    {}, {"language": "de"}, {"language": "en", "user_id": str(OTHER_USER_ID)},
])
def test_invalid_creation_rejected(session_client, payload):
    response = session_client.post(
        "/api/v1/sessions", json=payload, headers=headers(),
    )
    assert response.status_code == 422


def test_viewer_scope_and_unique_identity(session_client):
    responses = [
        session_client.post(
            f"/api/v1/sessions/{SESSION_ID}/viewer-token",
            headers=headers(),
        )
        for _ in range(2)
    ]
    for response in responses:
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"livekit", "expires_at"}
        claims = jwt.decode(
            body["livekit"]["access_token"], SECRET,
            algorithms=["HS256"], issuer=KEY,
        )
        assert claims["video"]["room"] == f"visionassist_{SESSION_ID}"
        # The dashboard helper may talk to the phone: microphone only.
        assert claims["video"]["canPublish"] is True
        assert claims["video"]["canPublishSources"] == ["microphone"]
        assert claims["video"]["canSubscribe"] is True
        assert SECRET not in response.text

    assert (
        responses[0].json()["livekit"]["participant_identity"]
        != responses[1].json()["livekit"]["participant_identity"]
    )


def test_wrong_owner_denied(session_client):
    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/viewer-token",
        headers=headers(OTHER_USER_ID),
    )
    assert response.status_code == 404
    assert "access_token" not in response.text


@pytest.mark.parametrize("state", ["stopping", "stopped", "failed"])
def test_terminal_states_deny_credentials(session_client, state):
    mutate_session(status=state)
    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/viewer-token",
        headers=headers(),
    )
    assert response.status_code == 409
    assert "access_token" not in response.text


def test_database_rejects_invalid_language(session_client):
    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        session = db.get(Session, SESSION_ID)
        session.language = "de"
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    finally:
        generator.close()


def test_stop_is_idempotent_and_blocks_viewer(session_client):
    url = f"/api/v1/sessions/{SESSION_ID}/stop"
    first = session_client.post(url, headers=headers())
    second = session_client.post(url, headers=headers())

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert set(first.json()) == {"session_id", "status", "requested_at"}
    assert first.json()["status"] == "stopping"

    viewer = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/viewer-token",
        headers=headers(),
    )
    assert viewer.status_code == 409


def test_stop_requires_authentication(session_client):
    response = session_client.post(f"/api/v1/sessions/{SESSION_ID}/stop")
    assert response.status_code == 401


def test_wrong_owner_cannot_stop(session_client):
    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop",
        headers=headers(OTHER_USER_ID),
    )
    assert response.status_code == 404

    viewer = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/viewer-token",
        headers=headers(),
    )
    assert viewer.status_code == 200


def test_stopped_session_stays_stopped(session_client):
    mutate_session(status="stopped")
    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop",
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "stopped"


def test_stop_rejects_invalid_uuid(session_client):
    response = session_client.post(
        "/api/v1/sessions/not-a-uuid/stop",
        headers=headers(),
    )
    assert response.status_code == 422


from backend.app.services.session_runtime import (
    AIStatus,
    RuntimeObservation,
    StreamStatus,
    WorkerStatus,
    get_runtime_observer,
)


@pytest.fixture
def observed_client(session_client):
    class FakeObserver:
        fail = False
        wrong_scope = False
        publishing = False
        usable = False

        def observe(self, session_id, room_name):
            if self.fail:
                raise RuntimeError("Simulated observation failure")
            return RuntimeObservation(
                session_id=uuid.uuid4() if self.wrong_scope else session_id,
                room_name=room_name,
                stream=StreamStatus(
                    state="connected",
                    camera_publishing=self.publishing,
                ),
                vision_worker=WorkerStatus(
                    state="degraded",
                    processed_frame_count=3,
                ),
                ai_service=AIStatus(state="unavailable"),
                usable_camera_video=self.usable,
            )

    observer = FakeObserver()
    app.dependency_overrides[get_runtime_observer] = lambda: observer
    try:
        yield session_client, observer
    finally:
        app.dependency_overrides.pop(get_runtime_observer, None)


def test_unconfigured_status_is_truthful(session_client):
    response = session_client.get(
        f"/api/v1/sessions/{SESSION_ID}/status",
        headers=headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "session_id", "status", "stream", "vision_worker", "ai_service",
    }
    assert body["status"] == "created"
    assert body["stream"] == {
        "state": "unavailable", "camera_publishing": False,
    }
    assert body["vision_worker"]["state"] == "unavailable"
    assert body["ai_service"]["state"] == "unavailable"


def test_connection_alone_does_not_activate(observed_client):
    client, observer = observed_client
    observer.publishing = True
    response = client.get(
        f"/api/v1/sessions/{SESSION_ID}/status", headers=headers(),
    )
    assert response.json()["status"] == "created"


def test_verified_video_activates_with_distinct_health(observed_client):
    client, observer = observed_client
    observer.publishing = observer.usable = True
    response = client.get(
        f"/api/v1/sessions/{SESSION_ID}/status", headers=headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "active"
    assert body["stream"]["state"] == "connected"
    assert body["vision_worker"]["state"] == "degraded"
    assert body["ai_service"]["state"] == "unavailable"


@pytest.mark.parametrize("state", ["stopping", "stopped", "failed"])
def test_late_camera_cannot_reactivate(observed_client, state):
    client, observer = observed_client
    mutate_session(status=state)
    observer.publishing = observer.usable = True
    response = client.get(
        f"/api/v1/sessions/{SESSION_ID}/status", headers=headers(),
    )
    assert response.json()["status"] == state


@pytest.mark.parametrize("failure", ["fail", "wrong_scope"])
def test_invalid_observation_is_unavailable(observed_client, failure):
    client, observer = observed_client
    setattr(observer, failure, True)
    observer.publishing = observer.usable = True
    response = client.get(
        f"/api/v1/sessions/{SESSION_ID}/status", headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "created"
    assert response.json()["stream"]["state"] == "unavailable"


def test_status_requires_authentication(session_client):
    response = session_client.get(f"/api/v1/sessions/{SESSION_ID}/status")
    assert response.status_code == 401


def test_status_rejects_wrong_owner(session_client):
    response = session_client.get(
        f"/api/v1/sessions/{SESSION_ID}/status",
        headers=headers(OTHER_USER_ID),
    )
    assert response.status_code == 404


def test_create_dispatches_private_worker_token(session_client):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    coordinator = app.dependency_overrides[get_worker_coordinator]()
    response = session_client.post(
        "/api/v1/sessions",
        json={"language": "en"},
        headers=headers(),
    )

    assert response.status_code == 201
    assert len(coordinator.starts) == 1

    command = coordinator.starts[0]
    assert str(command.session_id) == response.json()["session_id"]
    assert command.participant_identity == f"vision_{command.session_id}"
    assert command.room_name == response.json()["livekit"]["room_name"]

    worker_token = command.access_token.get_secret_value()
    payload = jwt.decode(
        worker_token, SECRET, algorithms=["HS256"], issuer=KEY,
    )
    assert payload["video"]["canPublish"] is False
    assert payload["video"]["canSubscribe"] is True
    assert worker_token not in response.text

    # A ready worker alone must not activate the camera session.
    assert response.json()["status"] == "created"


def test_failed_worker_start_returns_no_credentials(session_client, monkeypatch):
    from sqlalchemy import select
    from backend.app.services.worker_coordinator import get_worker_coordinator

    coordinator = app.dependency_overrides[get_worker_coordinator]()
    stops = []

    def fail_start(command):
        raise RuntimeError("Simulated startup failure")

    monkeypatch.setattr(coordinator, "start", fail_start)
    monkeypatch.setattr(
        coordinator, "stop",
        lambda session_id: stops.append(session_id),
    )

    response = session_client.post(
        "/api/v1/sessions",
        json={"language": "en"},
        headers=headers(),
    )

    assert response.status_code == 503
    assert "access_token" not in response.text
    assert SECRET not in response.text
    assert len(stops) == 1

    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        session = db.get(Session, stops[0])
        assert session.status == "failed"
    finally:
        generator.close()


def test_missing_coordinator_returns_unavailable(session_client):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    override = app.dependency_overrides.pop(get_worker_coordinator)
    try:
        response = session_client.post(
            "/api/v1/sessions",
            json={"language": "en"},
            headers=headers(),
        )
        assert response.status_code == 503
        assert "access_token" not in response.text
    finally:
        app.dependency_overrides[get_worker_coordinator] = override


def test_stop_dispatches_after_database_stop_marker(session_client, monkeypatch):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    coordinator = app.dependency_overrides[get_worker_coordinator]()
    calls = []

    def record_stop(session_id):
        generator = app.dependency_overrides[get_session]()
        db = next(generator)
        try:
            session = db.get(Session, session_id)
            assert session.status == "stopping"
            assert session.stop_requested_at is not None
            calls.append(session_id)
        finally:
            generator.close()

    monkeypatch.setattr(coordinator, "stop", record_stop)
    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop",
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "stopping"
    assert calls == [SESSION_ID]


def test_failed_stop_never_reports_cleanup_complete(
    session_client, monkeypatch, caplog,
):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    coordinator = app.dependency_overrides[get_worker_coordinator]()

    def fail_stop(session_id):
        raise RuntimeError("Simulated shutdown failure")

    monkeypatch.setattr(coordinator, "stop", fail_stop)
    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop",
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "stopping"
    assert "session_worker_stop_failed" in caplog.text

    viewer = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/viewer-token",
        headers=headers(),
    )
    assert viewer.status_code == 409


def test_wrong_owner_does_not_dispatch_stop(session_client, monkeypatch):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    coordinator = app.dependency_overrides[get_worker_coordinator]()
    calls = []
    monkeypatch.setattr(coordinator, "stop", lambda sid: calls.append(sid))

    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop",
        headers=headers(OTHER_USER_ID),
    )
    assert response.status_code == 404
    assert calls == []


@pytest.fixture
def room_admin_client(session_client):
    from backend.app.services.livekit_admin import get_room_admin

    class FakeRoomAdmin:
        def __init__(self):
            self.calls = []
            self.fail = False

        def delete_room(self, session_id, room_name):
            assert room_name == f"visionassist_{session_id}"
            self.calls.append(session_id)
            if self.fail:
                raise RuntimeError("Simulated room deletion failure")

    admin = FakeRoomAdmin()
    app.dependency_overrides[get_room_admin] = lambda: admin
    try:
        yield session_client, admin
    finally:
        app.dependency_overrides.pop(get_room_admin, None)


def test_confirmed_cleanup_finalizes_stop(room_admin_client):
    client, admin = room_admin_client
    response = client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "stopping"
    assert admin.calls == [SESSION_ID]

    status = client.get(
        f"/api/v1/sessions/{SESSION_ID}/status", headers=headers(),
    )
    assert status.json()["status"] == "stopped"


def test_room_failure_keeps_session_stopping(room_admin_client):
    client, admin = room_admin_client
    admin.fail = True
    client.post(f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers())

    status = client.get(
        f"/api/v1/sessions/{SESSION_ID}/status", headers=headers(),
    )
    assert status.json()["status"] == "stopping"


def test_worker_failure_still_disconnects_room(room_admin_client, monkeypatch):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    client, admin = room_admin_client
    coordinator = app.dependency_overrides[get_worker_coordinator]()

    def fail_stop(session_id):
        raise RuntimeError("Simulated worker failure")

    monkeypatch.setattr(coordinator, "stop", fail_stop)
    client.post(f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers())

    assert admin.calls == [SESSION_ID]
    status = client.get(
        f"/api/v1/sessions/{SESSION_ID}/status", headers=headers(),
    )
    assert status.json()["status"] == "stopping"


def test_wrong_owner_cannot_delete_room(room_admin_client):
    client, admin = room_admin_client
    response = client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop",
        headers=headers(OTHER_USER_ID),
    )
    assert response.status_code == 404
    assert admin.calls == []


def test_completed_stop_does_not_repeat_cleanup(room_admin_client):
    client, admin = room_admin_client
    first = client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )
    second = client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )
    assert second.json()["status"] == "stopped"
    assert first.json()["requested_at"] == second.json()["requested_at"]
    assert admin.calls == [SESSION_ID]


def cleanup_record():
    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        session = db.get(Session, SESSION_ID)
        return (
            session.status,
            session.worker_cleanup_confirmed_at,
            session.room_cleanup_confirmed_at,
        )
    finally:
        generator.close()


def test_worker_checkpoint_survives_coordinator_loss(
    room_admin_client, monkeypatch,
):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    client, admin = room_admin_client
    coordinator = app.dependency_overrides[get_worker_coordinator]()
    original_stop = coordinator.stop
    stops = []

    def record_stop(session_id):
        stops.append(session_id)
        return original_stop(session_id)

    monkeypatch.setattr(coordinator, "stop", record_stop)
    admin.fail = True

    first = client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )
    assert first.status_code == 200

    state, worker_done, room_done = cleanup_record()
    assert state == "stopping"
    assert worker_done is not None
    assert room_done is None

    # Simulate lost coordinator memory while retaining PostgreSQL state.
    monkeypatch.setitem(
        app.dependency_overrides, get_worker_coordinator, lambda: None,
    )
    admin.fail = False

    retry = client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )
    assert retry.status_code == 200

    state, worker_after, room_after = cleanup_record()
    assert state == "stopped"
    assert worker_after == worker_done
    assert room_after is not None
    assert stops == [SESSION_ID]


def test_recorded_room_cleanup_is_not_repeated(
    room_admin_client, monkeypatch,
):
    from backend.app.services.worker_coordinator import get_worker_coordinator

    client, admin = room_admin_client
    original_provider = app.dependency_overrides[get_worker_coordinator]

    monkeypatch.setitem(
        app.dependency_overrides, get_worker_coordinator, lambda: None,
    )
    client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )

    state, worker_done, room_done = cleanup_record()
    assert state == "stopping"
    assert worker_done is None
    assert room_done is not None
    assert admin.calls == [SESSION_ID]

    monkeypatch.setitem(
        app.dependency_overrides, get_worker_coordinator, original_provider,
    )
    client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )

    state, worker_after, room_after = cleanup_record()
    assert state == "stopped"
    assert worker_after is not None
    assert room_after == room_done
    assert admin.calls == [SESSION_ID]


def test_unavailable_cleanup_creates_no_false_checkpoints(
    session_client, monkeypatch,
):
    from backend.app.services.worker_coordinator import get_worker_coordinator
    from backend.app.services.livekit_admin import get_room_admin

    monkeypatch.setitem(
        app.dependency_overrides, get_worker_coordinator, lambda: None,
    )
    monkeypatch.setitem(
        app.dependency_overrides, get_room_admin, lambda: None,
    )

    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/stop", headers=headers(),
    )
    assert response.status_code == 200
    assert cleanup_record() == ("stopping", None, None)
