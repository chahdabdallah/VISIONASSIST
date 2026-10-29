import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from backend.app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


@pytest.fixture
def auth_secret(monkeypatch):
    secret = "test-secret-only-for-automated-tests-123456"
    monkeypatch.setenv("AUTH_JWT_SECRET", secret)
    return secret


def test_password_is_hashed_and_verified():
    password = "example-password-123"
    hashed = hash_password(password)

    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("incorrect-password", hashed)


def test_valid_access_token(auth_secret):
    user_id = uuid.uuid4()
    token = create_access_token(user_id)

    assert decode_access_token(token) == user_id


def test_invalid_access_token_is_rejected(auth_secret):
    with pytest.raises(ValueError, match="Invalid or expired"):
        decode_access_token("invalid-token")


def test_expired_access_token_is_rejected(auth_secret):
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iat": now - timedelta(minutes=10),
            "exp": now - timedelta(minutes=1),
            "purpose": "access",
        },
        auth_secret,
        algorithm="HS256",
    )

    with pytest.raises(ValueError, match="Invalid or expired"):
        decode_access_token(token)


def test_token_with_wrong_purpose_is_rejected(auth_secret):
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "purpose": "other",
        },
        auth_secret,
        algorithm="HS256",
    )

    with pytest.raises(ValueError, match="Invalid or expired"):
        decode_access_token(token)
