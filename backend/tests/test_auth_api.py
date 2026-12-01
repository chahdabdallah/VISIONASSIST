import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.security import create_access_token, hash_password
from backend.app.main import app
from backend.app.models.identity import Session, User, room_name_for_session
from database.session import get_session


USER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_USER_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
SESSION_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")


@pytest.fixture
def auth_client(monkeypatch):
    test_url = os.getenv("TEST_DATABASE_URL")
    if not test_url:
        pytest.skip("Set TEST_DATABASE_URL for PostgreSQL integration tests.")

    monkeypatch.setenv(
        "AUTH_JWT_SECRET",
        "test-secret-only-for-automated-tests-123456",
    )

    engine = create_engine(test_url, hide_parameters=True)

    with engine.connect() as connection:
        transaction = connection.begin()
        factory = sessionmaker(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

        with factory() as db:
            db.add_all([
                User(
                    id=USER_ID,
                    email="user@example.test",
                    password_hash=hash_password("correct-password"),
                ),
                User(
                    id=OTHER_USER_ID,
                    email="other@example.test",
                    password_hash=hash_password("other-password"),
                ),
            ])
            db.flush()
            db.add(
                Session(
                    id=SESSION_ID,
                    user_id=USER_ID,
                    status="created",
                    room_name=room_name_for_session(SESSION_ID),
                )
            )
            db.flush()
            db.commit()

        def override_get_session():
            with factory() as db:
                yield db

        app.dependency_overrides[get_session] = override_get_session

        try:
            with TestClient(app) as client:
                yield client
        finally:
            app.dependency_overrides.pop(get_session, None)
            transaction.rollback()

    engine.dispose()


def test_login_success(auth_client):
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.test", "password": "correct-password"},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]


def test_login_rejects_wrong_password(auth_client):
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.test", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_session_requires_authentication(auth_client):
    response = auth_client.get(f"/api/v1/sessions/{SESSION_ID}")

    assert response.status_code == 401


def test_owner_can_get_session(auth_client):
    token = create_access_token(USER_ID)
    response = auth_client.get(
        f"/api/v1/sessions/{SESSION_ID}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(SESSION_ID)


def test_other_user_cannot_get_session(auth_client):
    token = create_access_token(OTHER_USER_ID)
    response = auth_client.get(
        f"/api/v1/sessions/{SESSION_ID}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404


def test_session_rejects_invalid_uuid(auth_client):
    token = create_access_token(USER_ID)
    response = auth_client.get(
        "/api/v1/sessions/not-a-uuid",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422

def test_session_rejects_invalid_token(auth_client):
    response = auth_client.get(
        f"/api/v1/sessions/{SESSION_ID}",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401


def test_session_rejects_expired_token(auth_client):
    from datetime import datetime, timedelta, timezone
    import jwt

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(USER_ID),
            "iat": now - timedelta(minutes=10),
            "exp": now - timedelta(minutes=1),
            "purpose": "access",
        },
        "test-secret-only-for-automated-tests-123456",
        algorithm="HS256",
    )

    response = auth_client.get(
        f"/api/v1/sessions/{SESSION_ID}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401

def test_database_rejects_invalid_session_state(auth_client):
    import pytest
    from sqlalchemy.exc import IntegrityError

    session_generator = app.dependency_overrides[get_session]()
    db = next(session_generator)

    try:
        db.add(
            Session(
                id=uuid.uuid4(),
                user_id=USER_ID,
                status="invalid-state",
                room_name=f"visionassist_{uuid.uuid4()}",
            )
        )

        with pytest.raises(IntegrityError):
            db.flush()

        db.rollback()
    finally:
        session_generator.close()


def test_login_does_not_log_password_or_token(auth_client, caplog):
    password = "correct-password"

    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.test", "password": password},
    )

    assert response.status_code == 200
    token = response.json()["access_token"]

    assert password not in caplog.text
    assert token not in caplog.text

@pytest.fixture
def livekit_auth_client(monkeypatch, request):
    """Real PostgreSQL auth, with deterministic private media adapters."""
    from backend.app.core.config import get_settings
    from backend.app.services.livekit_admin import get_room_admin
    from backend.app.services.session_runtime import (
        UnconfiguredObserver, get_runtime_observer,
    )
    from backend.app.services.worker_coordinator import get_worker_coordinator
    from backend.app.services.worker_protocol import WorkerReply

    monkeypatch.setenv("LIVEKIT_API_KEY", "test-livekit-key")
    monkeypatch.setenv(
        "LIVEKIT_API_SECRET", "test-livekit-secret-12345678901234567890",
    )
    get_settings.cache_clear()

    class Coordinator:
        def start(self, command):
            return WorkerReply(
                request_id=command.request_id,
                session_id=command.session_id,
                state="ready",
            )

        def ensure(self, command):
            return WorkerReply(
                request_id=command.request_id,
                session_id=command.session_id,
                state="processing",
            )

        def stop(self, session_id):
            return WorkerReply(
                request_id=uuid.uuid4(), session_id=session_id,
                state="stopped", cleanup_complete=True,
            )

    # Configure dependencies before TestClient starts and caches settings.
    overrides = {
        get_worker_coordinator: lambda: Coordinator(),
        get_room_admin: lambda: None,
        get_runtime_observer: lambda: UnconfiguredObserver(),
    }
    previous = dict(app.dependency_overrides)
    app.dependency_overrides.update(overrides)
    try:
        yield request.getfixturevalue("auth_client")
    finally:
        for dependency in overrides:
            if dependency in previous:
                app.dependency_overrides[dependency] = previous[dependency]
            else:
                app.dependency_overrides.pop(dependency, None)
        get_settings.cache_clear()


# Targeted Sprint 1 integration tests: viewer tokens only.
def test_viewer_token_is_subscriber_only(livekit_auth_client, monkeypatch):
    import jwt
    monkeypatch.setenv("LIVEKIT_API_KEY", "test-livekit-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "test-livekit-secret-12345678901234567890")
    from backend.app.core.config import get_settings
    get_settings.cache_clear()
    try:
        token = create_access_token(USER_ID)
        response = livekit_auth_client.post(
            f"/api/v1/sessions/{SESSION_ID}/viewer-token",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["livekit"]["room_name"] == room_name_for_session(SESSION_ID)
        assert body["livekit"]["participant_identity"].startswith(f"dashboard_{SESSION_ID}_")
        claims = jwt.decode(
            body["livekit"]["access_token"],
            "test-livekit-secret-12345678901234567890",
            algorithms=["HS256"],
        )
        assert claims["iss"] == "test-livekit-key"
        grant = claims["video"]
        assert grant["room"] == room_name_for_session(SESSION_ID)
        assert grant["roomJoin"] is True
        assert grant["canSubscribe"] is True
        # The dashboard may talk to the phone, with a microphone only.
        assert grant["canPublish"] is True
        assert grant["canPublishSources"] == ["microphone"]
        assert grant["canPublishData"] is True
    finally:
        get_settings.cache_clear()


def test_viewer_token_other_user_hidden(livekit_auth_client, monkeypatch):
    monkeypatch.setenv("LIVEKIT_API_KEY", "test-livekit-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "test-livekit-secret-12345678901234567890")
    token = create_access_token(OTHER_USER_ID)
    response = livekit_auth_client.post(
        f"/api/v1/sessions/{SESSION_ID}/viewer-token",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 404


def test_viewer_token_requires_login(livekit_auth_client):
    response = livekit_auth_client.post(f"/api/v1/sessions/{SESSION_ID}/viewer-token")
    assert response.status_code == 401


# Targeted session creation/lifecycle tests. Existing viewer-token tests are preserved.
def test_lifecycle_create_session_scoped_camera_token(livekit_auth_client, monkeypatch):
    import jwt
    monkeypatch.setenv("LIVEKIT_API_KEY", "test-livekit-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "test-livekit-secret-12345678901234567890")
    from backend.app.core.config import get_settings
    get_settings.cache_clear()
    token = create_access_token(USER_ID)
    response = livekit_auth_client.post("/api/v1/sessions", json={"language": "fr"}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 201, response.text
    body = response.json()
    session_id = uuid.UUID(body["session_id"])
    assert body["status"] == "created" and body["language"] == "fr"
    assert body["created_at"]
    assert body["livekit"]["room_name"] == room_name_for_session(session_id)
    assert body["livekit"]["participant_identity"] == f"camera_{session_id}"
    claims = jwt.decode(body["livekit"]["access_token"], "test-livekit-secret-12345678901234567890", algorithms=["HS256"])
    grant = claims["video"]
    assert grant["roomJoin"] is True and grant["canPublish"] is True
    # The phone hears the dashboard helper and signals question recording.
    assert grant["canSubscribe"] is True and grant["canPublishData"] is True
    assert grant["room"] == room_name_for_session(session_id)
    assert grant["canPublishSources"] == ["camera", "microphone"]
    get_settings.cache_clear()


def test_camera_token_also_confirms_worker_recovery(livekit_auth_client):
    owner = {"Authorization": f"Bearer {create_access_token(USER_ID)}"}
    response = livekit_auth_client.post(
        f"/api/v1/sessions/{SESSION_ID}/camera-token", headers=owner,
    )
    assert response.status_code == 200, response.text
    assert response.json()["session_id"] == str(SESSION_ID)


def test_lifecycle_requires_auth_and_valid_language(livekit_auth_client, monkeypatch):
    monkeypatch.setenv("LIVEKIT_API_KEY", "test-livekit-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "test-livekit-secret-12345678901234567890")
    assert livekit_auth_client.post("/api/v1/sessions", json={"language": "en"}).status_code == 401
    token = create_access_token(USER_ID)
    response = livekit_auth_client.post("/api/v1/sessions", json={"language": "de"}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 422


def test_lifecycle_stop_owner_and_no_fake_health(livekit_auth_client):
    owner = {"Authorization": f"Bearer {create_access_token(USER_ID)}"}
    other = {"Authorization": f"Bearer {create_access_token(OTHER_USER_ID)}"}
    endpoint = f"/api/v1/sessions/{SESSION_ID}/stop"
    assert livekit_auth_client.post(endpoint).status_code == 401
    assert livekit_auth_client.post(endpoint, headers=other).status_code == 404
    result = livekit_auth_client.post(endpoint, headers=owner)
    assert result.status_code == 200 and result.json()["status"] == "stopping"
    assert livekit_auth_client.post(endpoint, headers=owner).json()["status"] == "stopping"
    status_result = livekit_auth_client.get(f"/api/v1/sessions/{SESSION_ID}/status", headers=owner)
    assert status_result.status_code == 200
    body = status_result.json()
    assert body["status"] == "stopping"
    assert body["stream"] == {"state": "unavailable", "camera_publishing": False}
    assert body["vision_worker"]["state"] == "unavailable"
    assert livekit_auth_client.get(f"/api/v1/sessions/{SESSION_ID}/status", headers=other).status_code == 404


def test_lifecycle_stopped_session_cannot_issue_viewer_token(livekit_auth_client, monkeypatch):
    monkeypatch.setenv("LIVEKIT_API_KEY", "test-livekit-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "test-livekit-secret-12345678901234567890")
    owner = {"Authorization": f"Bearer {create_access_token(USER_ID)}"}
    livekit_auth_client.post(f"/api/v1/sessions/{SESSION_ID}/stop", headers=owner)
    response = livekit_auth_client.post(f"/api/v1/sessions/{SESSION_ID}/viewer-token", headers=owner)
    assert response.status_code == 409


def test_register_creates_account_and_signs_in(auth_client):
    response = auth_client.post(
        "/api/v1/auth/register",
        json={"email": "  New.User@Example.TEST ", "password": "a-long-password-123"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["token_type"] == "bearer"
    token = response.json()["access_token"]

    # The new account signs in normally, with the normalized email.
    login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "new.user@example.test", "password": "a-long-password-123"},
    )
    assert login.status_code == 200
    # Its token is accepted; it has no phone session yet.
    current = auth_client.get(
        "/api/v1/sessions/current", headers={"Authorization": f"Bearer {token}"},
    )
    assert current.status_code == 404


def test_register_rejects_an_existing_email(auth_client):
    response = auth_client.post(
        "/api/v1/auth/register",
        json={"email": "USER@example.test", "password": "a-long-password-123"},
    )
    assert response.status_code == 409
    # The existing account is unchanged.
    login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.test", "password": "correct-password"},
    )
    assert login.status_code == 200


@pytest.mark.parametrize("email,password", [
    ("no-at-sign.example", "a-long-password-123"),
    ("user@nodot", "a-long-password-123"),
    ("short@example.test", "too-short"),
])
def test_register_rejects_invalid_details(auth_client, email, password):
    response = auth_client.post(
        "/api/v1/auth/register", json={"email": email, "password": password},
    )
    assert response.status_code == 422
    login = auth_client.post(
        "/api/v1/auth/login", json={"email": email, "password": password},
    )
    assert login.status_code == 401


def test_register_does_not_log_password_or_token(auth_client, caplog):
    password = "a-very-secret-password"
    response = auth_client.post(
        "/api/v1/auth/register",
        json={"email": "logcheck@example.test", "password": password},
    )
    assert response.status_code == 201
    assert password not in caplog.text
    assert response.json()["access_token"] not in caplog.text
