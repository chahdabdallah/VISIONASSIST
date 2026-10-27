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
