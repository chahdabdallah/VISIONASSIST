"""Frame API checks using Member 2's real repository."""

import uuid

import pytest

from backend.app.models.identity import Session
from database.base import utc_now
from vision.storage.orm_models import VisualFrame

from test_question_upload_api import upload_setup, USER_ID, SESSION_ID
from test_dashboard_endpoints import history
from backend.app.core.security import create_access_token


def headers():
    return {"Authorization": "Bearer " + create_access_token(USER_ID)}


def frame(db, **changes):
    values = dict(
        frame_id=uuid.uuid4(),
        session_id=SESSION_ID,
        captured_at=utc_now(),
        received_at=utc_now(),
        image_path="synthetic-private-image.jpg",
        width=100,
        height=80,
        processing_status="completed",
    )
    values.update(changes)
    row = VisualFrame(**values)
    db.add(row)
    db.flush()
    return row


def frames(client, **params):
    return client.get(
        "/api/v1/frames",
        params={"session_id": str(SESSION_ID), **params},
        headers=headers(),
    )


def test_empty_frames(upload_setup):
    client, db, store = upload_setup
    response = frames(client)
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None}
    assert "no-store" in response.headers["cache-control"]


def test_frame_details_hide_storage_path(upload_setup):
    client, db, store = upload_setup
    row = frame(db)
    db.commit()

    response = client.get(
        f"/api/v1/frames/{row.frame_id}", headers=headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["frame_id"] == str(row.frame_id)
    assert body["session_id"] == str(SESSION_ID)
    assert body["captured_at"].endswith("Z")
    assert body["ocr"] == []
    assert body["objects"] == []
    assert body["width"] == 100
    assert "image_path" not in body
    assert "synthetic-private-image" not in response.text
    assert "no-store" in response.headers["cache-control"]


def test_frame_pagination_equal_timestamps(upload_setup):
    client, db, store = upload_setup
    moment = utc_now()
    ids = [uuid.UUID(int=value) for value in (101, 102, 103)]
    for value in ids:
        frame(db, frame_id=value, captured_at=moment)
    db.commit()

    first = frames(client, limit=2)
    assert first.status_code == 200
    body = first.json()
    assert [item["frame_id"] for item in body["items"]] == [
        str(ids[2]), str(ids[1]),
    ]
    assert body["next_cursor"]

    second = frames(client, limit=2, cursor=body["next_cursor"])
    assert second.status_code == 200
    assert [item["frame_id"] for item in second.json()["items"]] == [
        str(ids[0]),
    ]
    assert second.json()["next_cursor"] is None


def test_frames_require_authentication(upload_setup):
    client, db, store = upload_setup
    row = frame(db)
    db.commit()
    assert client.get(
        "/api/v1/frames", params={"session_id": str(SESSION_ID)},
    ).status_code == 401
    assert client.get(
        f"/api/v1/frames/{row.frame_id}",
    ).status_code == 401


def test_unknown_frame_is_404(upload_setup):
    client, db, store = upload_setup
    assert client.get(
        f"/api/v1/frames/{uuid.uuid4()}", headers=headers(),
    ).status_code == 404


def test_other_owner_frame_is_404(upload_setup):
    from sqlalchemy import select
    from backend.app.models.identity import User

    client, db, store = upload_setup
    other = db.scalar(select(User).where(User.id != USER_ID))
    other_session = Session(
        id=uuid.uuid4(),
        user_id=other.id,
        room_name="visionassist_" + str(uuid.uuid4()),
        status="active",
        language="en",
    )
    db.add(other_session)
    db.flush()
    row = frame(db, session_id=other_session.id)
    db.commit()

    assert frames(
        client, session_id=str(other_session.id),
    ).status_code == 404
    assert client.get(
        f"/api/v1/frames/{row.frame_id}", headers=headers(),
    ).status_code == 404


@pytest.mark.parametrize("limit", [0, -1, 101])
def test_frame_limit_bounded(upload_setup, limit):
    client, db, store = upload_setup
    assert frames(client, limit=limit).status_code == 422


def test_naive_time_filter_rejected(upload_setup):
    client, db, store = upload_setup
    assert frames(
        client, start_time="2026-11-03T12:00:00",
    ).status_code == 422


def test_reversed_time_range_rejected(upload_setup):
    client, db, store = upload_setup
    assert frames(
        client,
        start_time="2026-11-04T12:00:00Z",
        end_time="2026-11-03T12:00:00Z",
    ).status_code == 422


def test_changed_filters_reject_cursor(upload_setup):
    client, db, store = upload_setup
    frame(db)
    frame(db)
    db.commit()
    first = frames(client, limit=1)
    assert first.status_code == 200
    cursor = first.json()["next_cursor"]
    assert cursor
    assert frames(
        client, cursor=cursor, start_time="2020-01-01T00:00:00Z",
    ).status_code == 422


def test_question_cursor_rejected_for_frames(upload_setup):
    from backend.app.services.dashboard_pagination import encode_cursor

    client, db, store = upload_setup
    cursor = encode_cursor(
        "questions", SESSION_ID, utc_now(), uuid.uuid4(),
    )
    assert frames(client, cursor=cursor).status_code == 422


def test_deleted_frame_is_unavailable(upload_setup):
    client, db, store = upload_setup
    row = frame(db)
    frame_id = row.frame_id
    db.commit()
    db.delete(row)
    db.commit()

    assert client.get(
        f"/api/v1/frames/{frame_id}", headers=headers(),
    ).status_code == 404
    assert frames(client).json()["items"] == []

from test_auth_api import auth_client  # noqa: F401



def test_annotations_stay_with_their_frame(upload_setup):
    from vision.storage.orm_models import FrameOCR, FrameObject

    client, db, store = upload_setup
    first = frame(db)
    second = frame(db)
    db.add(FrameOCR(
        frame_id=first.frame_id,
        text="Synthetic label",
        normalized_text="synthetic label",
        language="en",
        confidence=0.9,
        bounding_box=[1, 2, 30, 40],
    ))
    db.add(FrameObject(
        frame_id=second.frame_id,
        label="synthetic-object",
        confidence=0.8,
        bounding_box=[2, 3, 40, 50],
        model_name="test-fixture",
    ))
    db.commit()

    a = client.get(
        f"/api/v1/frames/{first.frame_id}", headers=headers(),
    )
    b = client.get(
        f"/api/v1/frames/{second.frame_id}", headers=headers(),
    )
    assert a.status_code == b.status_code == 200
    assert a.json()["ocr"] == [{
        "text": "Synthetic label",
        "confidence": 0.9,
        "bounding_box": [1, 2, 30, 40],
    }]
    assert a.json()["objects"] == []
    assert b.json()["ocr"] == []
    assert b.json()["objects"] == [{
        "label": "synthetic-object",
        "confidence": 0.8,
        "bounding_box": [2, 3, 40, 50],
    }]


def test_time_filter_uses_real_repository(upload_setup):
    from datetime import timedelta

    client, db, store = upload_setup
    moment = utc_now()
    frame(db, captured_at=moment - timedelta(hours=2))
    included = frame(db, captured_at=moment)
    frame(db, captured_at=moment + timedelta(hours=2))
    db.commit()

    response = frames(
        client,
        start_time=(moment - timedelta(minutes=1)).isoformat(),
        end_time=(moment + timedelta(minutes=1)).isoformat(),
    )
    assert response.status_code == 200
    assert [item["frame_id"] for item in response.json()["items"]] == [
        str(included.frame_id),
    ]
