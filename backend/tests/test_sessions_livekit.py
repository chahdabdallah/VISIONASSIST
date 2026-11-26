"""Scoped-token tests. Real-room integration is verified separately."""

import uuid

import jwt
import pytest

from backend.app.services.livekit_tokens import issue_room_credential


KEY = "automated-test-key"
SECRET = "automated-test-secret-not-for-real-use-123456"
SESSION_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")


def issue(role, **kwargs):
    return issue_room_credential(
        SESSION_ID,
        role,
        api_key=KEY,
        api_secret=SECRET,
        **kwargs,
    )


def claims(credential):
    return jwt.decode(
        credential.access_token,
        SECRET,
        algorithms=["HS256"],
        issuer=KEY,
    )


@pytest.mark.parametrize("role", ["camera", "dashboard", "vision"])
def test_role_permissions_and_expiry(role):
    credential = issue(role)
    payload = claims(credential)
    grants = payload["video"]

    assert grants["room"] == f"visionassist_{SESSION_ID}"
    assert grants["roomJoin"] is True
    # Helper voice call: phone and dashboard may publish a microphone and
    # call messages; the vision worker never publishes anything.
    assert grants["canPublish"] is (role in ("camera", "dashboard"))
    assert grants["canSubscribe"] is True
    assert grants["canPublishData"] is (role in ("camera", "dashboard"))
    assert grants["canUpdateOwnMetadata"] is False

    if role == "camera":
        assert grants["canPublishSources"] == ["camera", "microphone"]
    elif role == "dashboard":
        assert grants["canPublishSources"] == ["microphone"]
    else:
        assert not grants.get("canPublishSources")

    for permission in ("roomAdmin", "roomCreate", "roomList", "roomRecord"):
        assert not grants.get(permission, False)

    assert payload["sub"] == credential.participant_identity
    assert credential.expires_at.timestamp() == payload["exp"]
    assert 0 < payload["exp"] - payload["nbf"] <= 300
    assert credential.access_token not in repr(credential)


def test_dashboard_identity_is_unique():
    first = issue("dashboard")
    second = issue("dashboard")
    assert first.participant_identity != second.participant_identity
    assert first.participant_identity.startswith(f"dashboard_{SESSION_ID}_")


@pytest.mark.parametrize("role", ["camera", "vision"])
def test_reserved_identity(role):
    assert issue(role).participant_identity == f"{role}_{SESSION_ID}"


@pytest.mark.parametrize("ttl", [0, 59, 901])
def test_invalid_ttl_rejected(ttl):
    with pytest.raises(ValueError):
        issue("camera", ttl_seconds=ttl)


def test_invalid_role_rejected():
    with pytest.raises(ValueError):
        issue("admin")


def test_wrong_signing_key_rejected():
    credential = issue("camera")
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(
            credential.access_token,
            "different-test-secret-not-for-real-use-123456",
            algorithms=["HS256"],
            issuer=KEY,
        )
