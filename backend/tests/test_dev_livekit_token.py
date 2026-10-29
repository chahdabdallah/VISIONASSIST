import uuid

import jwt
import pytest

from backend.scripts.dev_livekit_token import make_token


SESSION_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")
FAKE_KEY = "test-api-key"
FAKE_SECRET = "test-livekit-secret-for-tests-only-123456"


def decode_test_token(token):
    return jwt.decode(
        token,
        FAKE_SECRET,
        algorithms=["HS256"],
        issuer=FAKE_KEY,
    )


def test_camera_token_permissions():
    claims = decode_test_token(
        make_token(SESSION_ID, "camera", FAKE_KEY, FAKE_SECRET)
    )

    assert claims["sub"] == f"camera_{SESSION_ID}"
    assert claims["video"]["room"] == f"visionassist_{SESSION_ID}"
    assert claims["video"]["roomJoin"] is True
    assert claims["video"]["canPublish"] is True
    assert claims["video"]["canPublishSources"] == ["camera"]
    assert claims["video"]["canSubscribe"] is False
    assert claims["video"]["canPublishData"] is False
    assert 0 < claims["exp"] - claims["nbf"] <= 15 * 60


def test_vision_token_permissions():
    claims = decode_test_token(
        make_token(SESSION_ID, "vision", FAKE_KEY, FAKE_SECRET)
    )

    assert claims["sub"] == f"vision_{SESSION_ID}"
    assert claims["video"]["room"] == f"visionassist_{SESSION_ID}"
    assert claims["video"]["roomJoin"] is True
    assert claims["video"]["canPublish"] is False
    assert claims["video"]["canSubscribe"] is True
    assert claims["video"]["canPublishData"] is False


def test_invalid_role_is_rejected():
    with pytest.raises(ValueError):
        make_token(SESSION_ID, "admin", FAKE_KEY, FAKE_SECRET)
