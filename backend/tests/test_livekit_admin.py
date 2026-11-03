from types import SimpleNamespace
from unittest.mock import AsyncMock
import uuid

import pytest
from livekit import api

from backend.app.services.livekit_admin import (
    LiveKitControlError,
    LiveKitRoomAdmin,
)


SESSION_ID = uuid.UUID("66666666-6666-4666-8666-666666666666")
ROOM = f"visionassist_{SESSION_ID}"


@pytest.fixture
def admin_setup(monkeypatch):
    room = SimpleNamespace(
        delete_room=AsyncMock(),
        list_participants=AsyncMock(
            return_value=SimpleNamespace(participants=[])
        ),
    )
    client = SimpleNamespace(room=room, aclose=AsyncMock())
    constructors = []

    def create_client(**kwargs):
        constructors.append(kwargs)
        return client

    monkeypatch.setattr(api, "LiveKitAPI", create_client)
    admin = LiveKitRoomAdmin(
        url="ws://localhost:7880",
        api_key="test-key",
        api_secret="test-secret-not-for-real-use",
    )
    return admin, client, constructors


def test_delete_scoped_room_and_close_client(admin_setup):
    admin, client, constructors = admin_setup
    admin.delete_room(SESSION_ID, ROOM)

    request = client.room.delete_room.call_args.args[0]
    assert request.room == ROOM
    assert constructors[0]["url"] == "http://localhost:7880"
    client.aclose.assert_awaited_once()
    assert admin.api_secret not in repr(admin)


def test_wrong_room_rejected_before_network(admin_setup):
    admin, client, constructors = admin_setup
    with pytest.raises(ValueError):
        admin.delete_room(SESSION_ID, "unrelated_room")
    assert constructors == []


def test_absent_camera_is_disconnected(admin_setup):
    admin, client, _ = admin_setup
    result = admin.camera_publication(SESSION_ID, ROOM)
    assert result.state == "disconnected"
    assert result.camera_publishing is False


@pytest.mark.parametrize(
    "identity,source,muted,expected",
    [
        (f"camera_{SESSION_ID}", api.TrackSource.CAMERA, False, True),
        (f"camera_{SESSION_ID}", api.TrackSource.CAMERA, True, False),
        (f"camera_{SESSION_ID}", api.TrackSource.SCREEN_SHARE, False, False),
        ("unrelated_camera", api.TrackSource.CAMERA, False, False),
    ],
)
def test_camera_scope_and_source(
    admin_setup, identity, source, muted, expected,
):
    admin, client, _ = admin_setup
    participant = SimpleNamespace(
        identity=identity,
        tracks=[
            SimpleNamespace(
                type=api.TrackType.VIDEO,
                source=source,
                muted=muted,
            )
        ],
    )
    client.room.list_participants.return_value = SimpleNamespace(
        participants=[participant]
    )

    result = admin.camera_publication(SESSION_ID, ROOM)
    assert result.camera_publishing is expected


def test_server_failure_is_unavailable_and_client_closed(admin_setup):
    admin, client, _ = admin_setup
    client.room.list_participants.side_effect = RuntimeError("test failure")

    result = admin.camera_publication(SESSION_ID, ROOM)
    assert result.state == "unavailable"
    assert result.camera_publishing is False
    client.aclose.assert_awaited_once()


def test_delete_failure_does_not_report_success(admin_setup):
    admin, client, _ = admin_setup
    client.room.delete_room.side_effect = RuntimeError("test failure")

    with pytest.raises(LiveKitControlError):
        admin.delete_room(SESSION_ID, ROOM)
    client.aclose.assert_awaited_once()


def test_missing_room_deletion_is_idempotent(admin_setup):
    admin, client, _ = admin_setup
    client.room.delete_room.side_effect = api.TwirpError(
        "not_found", "test room does not exist", status=404,
    )

    admin.delete_room(SESSION_ID, ROOM)
    client.aclose.assert_awaited_once()
