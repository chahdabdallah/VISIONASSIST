import uuid

import pytest

from backend.tests.test_session_api import (
    session_client,
    mutate_session,
    USER_ID,
    OTHER_USER_ID,
    SESSION_ID,
    KEY,
    SECRET,
)
from backend.tests.test_auth_api import auth_client
from backend.app.main import app
from backend.app.services.livekit_tokens import issue_room_credential
from backend.app.services.session_dispatch import (
    SessionDispatchDenied,
    start_session_worker,
)
from backend.app.services.worker_protocol import WorkerReply
from database.base import utc_now
from database.session import get_session


class RecordingCoordinator:
    def __init__(self):
        self.calls = []

    def start(self, command):
        self.calls.append(command)
        return WorkerReply(
            request_id=command.request_id,
            session_id=command.session_id,
            state="ready",
        )


def issue(session_id, role):
    return issue_room_credential(
        session_id, role, api_key=KEY, api_secret=SECRET,
    )


def dispatch(user_id, coordinator):
    generator = app.dependency_overrides[get_session]()
    db = next(generator)
    try:
        reply = start_session_worker(
            db, SESSION_ID, user_id,
            coordinator=coordinator,
            issue=issue,
        )
        db.commit()
        return reply
    except Exception:
        db.rollback()
        raise
    finally:
        generator.close()


def test_authorized_dispatch_uses_private_worker_identity(session_client):
    coordinator = RecordingCoordinator()
    reply = dispatch(USER_ID, coordinator)
    assert reply.state == "ready"
    assert len(coordinator.calls) == 1
    command = coordinator.calls[0]
    assert command.participant_identity == f"vision_{SESSION_ID}"
    assert command.room_name == f"visionassist_{SESSION_ID}"


def test_wrong_owner_never_dispatches(session_client):
    coordinator = RecordingCoordinator()
    with pytest.raises(SessionDispatchDenied):
        dispatch(OTHER_USER_ID, coordinator)
    assert coordinator.calls == []


@pytest.mark.parametrize("state", ["stopping", "stopped", "failed"])
def test_fresh_coordinator_cannot_restart_terminal_session(session_client, state):
    mutate_session(status=state)
    coordinator = RecordingCoordinator()
    with pytest.raises(SessionDispatchDenied):
        dispatch(USER_ID, coordinator)
    assert coordinator.calls == []


def test_stop_marker_prevents_dispatch_even_if_state_is_created(session_client):
    mutate_session(status="created", stop_requested_at=utc_now())
    coordinator = RecordingCoordinator()
    with pytest.raises(SessionDispatchDenied):
        dispatch(USER_ID, coordinator)
    assert coordinator.calls == []
