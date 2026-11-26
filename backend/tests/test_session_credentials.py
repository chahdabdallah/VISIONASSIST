import jwt
import pytest

from backend.tests.test_auth_api import auth_client
from backend.tests.test_session_api import (
    session_client,
    mutate_session,
    headers,
    USER_ID,
    OTHER_USER_ID,
    SESSION_ID,
    KEY,
    SECRET,
)
from backend.app.main import app
from backend.app.services.livekit_tokens import issue_room_credential
from backend.app.services.session_credentials import (
    SessionCredentialDenied,
    SessionCredentialNotFound,
    issue_owned_participant_credential,
)
from database.base import utc_now
from database.session import get_session


def mint(role, user_id=USER_ID):
    def issue(session_id, participant_role):
        return issue_room_credential(
            session_id, participant_role,
            api_key=KEY, api_secret=SECRET,
        )

    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        credential = issue_owned_participant_credential(
            db, SESSION_ID, user_id,
            role=role,
            issue=issue,
        )
        db.commit()
        return credential
    except Exception:
        db.rollback()
        raise
    finally:
        generator.close()


@pytest.mark.parametrize("state", ["created", "active"])
@pytest.mark.parametrize("role", ["camera", "dashboard"])
def test_owned_live_session_can_renew(session_client, state, role):
    mutate_session(status=state)
    credential = mint(role)
    claims = jwt.decode(
        credential.access_token, SECRET,
        algorithms=["HS256"], issuer=KEY,
    )
    assert claims["video"]["room"] == f"visionassist_{SESSION_ID}"
    assert claims["video"]["canPublish"] is True
    assert claims["video"]["canSubscribe"] is True
    expected_sources = (
        ["camera", "microphone"] if role == "camera" else ["microphone"]
    )
    assert claims["video"]["canPublishSources"] == expected_sources


@pytest.mark.parametrize("state", ["stopping", "stopped", "failed"])
@pytest.mark.parametrize("role", ["camera", "dashboard"])
def test_terminal_session_cannot_renew(session_client, state, role):
    mutate_session(status=state)
    with pytest.raises(SessionCredentialDenied):
        mint(role)


@pytest.mark.parametrize("role", ["camera", "dashboard"])
def test_wrong_owner_cannot_renew(session_client, role):
    with pytest.raises(SessionCredentialNotFound):
        mint(role, OTHER_USER_ID)


@pytest.mark.parametrize("role", ["camera", "dashboard"])
def test_stop_marker_prevents_renewal(session_client, role):
    mutate_session(status="created", stop_requested_at=utc_now())
    with pytest.raises(SessionCredentialDenied):
        mint(role)


def test_camera_identity_stays_stable_for_reconnect(session_client):
    first = mint("camera")
    second = mint("camera")
    assert first.participant_identity == second.participant_identity
    assert first.participant_identity == f"camera_{SESSION_ID}"


def test_public_participant_service_rejects_worker_role(session_client):
    with pytest.raises(ValueError):
        mint("vision")


@pytest.mark.parametrize("role", ["camera", "dashboard"])
def test_corrupt_room_mapping_denies_renewal(session_client, role):
    mutate_session(room_name="unrelated_room")
    with pytest.raises(SessionCredentialDenied):
        mint(role)


def test_viewer_endpoint_checks_stop_marker(session_client):
    mutate_session(status="created", stop_requested_at=utc_now())
    response = session_client.post(
        f"/api/v1/sessions/{SESSION_ID}/viewer-token",
        headers=headers(),
    )
    assert response.status_code == 409
    assert "access_token" not in response.text
