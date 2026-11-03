"""Renewal authorization against PostgreSQL with a controlled coordinator."""

import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest

from backend.app.models.identity import Session
from backend.app.services.worker_renewal import SessionCredentialRenewalBatch
from database.base import utc_now

from test_question_upload_api import auth_client, upload_setup, SESSION_ID
from test_question_maintenance import factory_for


class RenewalCoordinator:
    def __init__(self, session_id):
        self.session_id = session_id
        self.commands = []
        self.fail = False

    def renewal_candidates(self, *, limit):
        return [self.session_id]

    def refresh(self, command):
        if self.fail:
            raise RuntimeError("Synthetic renewal failure.")
        self.commands.append(command)


def renewal_batch(db, store, session_id=SESSION_ID):
    coordinator = RenewalCoordinator(session_id)
    issued = []

    def issue(authorized_session_id, role):
        issued.append((authorized_session_id, role))
        return SimpleNamespace(
            participant_identity=f"vision_{authorized_session_id}",
            access_token="synthetic-renewal-token",
            expires_at=utc_now() + timedelta(minutes=5),
        )

    batch = SessionCredentialRenewalBatch(
        factory_for(db), coordinator, issue, "ws://localhost:7880",
    )
    return batch, coordinator, issued


def test_active_session_receives_private_scoped_renewal(upload_setup):
    client, db, store = upload_setup
    batch, coordinator, issued = renewal_batch(db, store)
    batch()

    assert issued == [(SESSION_ID, "vision")]
    assert len(coordinator.commands) == 1
    command = coordinator.commands[0]
    assert command.session_id == SESSION_ID
    assert command.room_name == f"visionassist_{SESSION_ID}"
    assert command.participant_identity == f"vision_{SESSION_ID}"
    assert "synthetic-renewal-token" not in repr(command)


@pytest.mark.parametrize("status", ["stopping", "stopped", "failed"])
def test_terminal_session_receives_no_renewal(upload_setup, status):
    client, db, store = upload_setup
    db.get(Session, SESSION_ID).status = status
    db.commit()
    batch, coordinator, issued = renewal_batch(db, store)

    batch()

    assert issued == []
    assert coordinator.commands == []


def test_stop_marker_prevents_renewal_even_if_active(upload_setup):
    client, db, store = upload_setup
    db.get(Session, SESSION_ID).stop_requested_at = utc_now()
    db.commit()
    batch, coordinator, issued = renewal_batch(db, store)

    batch()

    assert issued == []
    assert coordinator.commands == []


def test_unknown_session_receives_no_renewal(upload_setup):
    client, db, store = upload_setup
    batch, coordinator, issued = renewal_batch(db, store, uuid.uuid4())
    batch()
    assert issued == []
    assert coordinator.commands == []


def test_delivery_failure_can_retry(upload_setup):
    client, db, store = upload_setup
    batch, coordinator, issued = renewal_batch(db, store)
    coordinator.fail = True
    batch()
    assert coordinator.commands == []

    coordinator.fail = False
    batch()
    assert len(coordinator.commands) == 1
