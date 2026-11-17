"""Dashboard history authorization and deterministic pagination."""

import uuid

import pytest
from sqlalchemy import select

from backend.app.core.security import create_access_token
from backend.app.models.identity import User
from backend.app.models.questions import Answer
from database.base import utc_now

from test_question_ingestion import new_question
from test_question_upload_api import auth_client, upload_setup, USER_ID, SESSION_ID


def history(client, **params):
    return client.get(
        "/api/v1/questions",
        params={"session_id": str(SESSION_ID), **params},
        headers={"Authorization": "Bearer " + create_access_token(USER_ID)},
    )


def test_history_empty(upload_setup):
    client, db, store = upload_setup
    response = history(client)
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None}
    assert "no-store" in response.headers["cache-control"]


def test_history_equal_timestamps_have_no_duplicates(upload_setup):
    client, db, store = upload_setup
    moment = utc_now()
    ids = [
        uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1"),
        uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"),
        uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3"),
    ]
    for question_id in ids:
        db.add(new_question(id=question_id, created_at=moment))
    db.commit()

    first = history(client, limit=2)
    assert first.status_code == 200
    body = first.json()
    assert [item["question_id"] for item in body["items"]] == [
        str(ids[2]), str(ids[1]),
    ]
    assert body["next_cursor"]

    second = history(client, limit=2, cursor=body["next_cursor"])
    assert second.status_code == 200
    assert [item["question_id"] for item in second.json()["items"]] == [str(ids[0])]
    assert second.json()["next_cursor"] is None


def test_pending_and_failed_history_is_visible_without_answers(upload_setup):
    client, db, store = upload_setup
    db.add(new_question(status="queued"))
    db.add(new_question(status="failed"))
    db.commit()

    response = history(client)
    assert response.status_code == 200
    items = response.json()["items"]
    assert {item["status"] for item in items} == {"queued", "failed"}
    for item in items:
        assert item["answer_text"] is None
        assert item["uncertain"] is None
        assert item["evidence_frame_ids"] == []
        assert item["created_at"].endswith("Z")
        assert "input_audio_key" not in item


def test_completed_answer_is_returned(upload_setup):
    client, db, store = upload_setup
    question = new_question(status="completed", completed_at=utc_now())
    db.add(question)
    db.flush()
    db.add(Answer(
        question_id=question.id,
        answer_text="Synthetic fixture answer.",
        uncertain=True,
    ))
    db.commit()

    response = history(client)
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["answer_text"] == "Synthetic fixture answer."
    assert item["uncertain"] is True
    assert item["completed_at"].endswith("Z")


def test_history_requires_authentication(upload_setup):
    client, db, store = upload_setup
    response = client.get(
        "/api/v1/questions", params={"session_id": str(SESSION_ID)},
    )
    assert response.status_code == 401


def test_history_wrong_owner_is_404(upload_setup):
    client, db, store = upload_setup
    other = db.scalar(select(User).where(User.id != USER_ID))
    assert other is not None
    response = client.get(
        "/api/v1/questions",
        params={"session_id": str(SESSION_ID)},
        headers={"Authorization": "Bearer " + create_access_token(other.id)},
    )
    assert response.status_code == 404


def test_history_unknown_session_is_404(upload_setup):
    client, db, store = upload_setup
    assert history(client, session_id=str(uuid.uuid4())).status_code == 404


@pytest.mark.parametrize("limit", [0, -1, 101])
def test_history_limit_is_bounded(upload_setup, limit):
    client, db, store = upload_setup
    assert history(client, limit=limit).status_code == 422


def test_history_malformed_cursor_is_rejected(upload_setup):
    client, db, store = upload_setup
    assert history(client, cursor="not-a-valid-cursor").status_code == 422


def test_cursor_cannot_cross_sessions(upload_setup):
    from backend.app.services.dashboard_pagination import encode_cursor

    client, db, store = upload_setup
    cursor = encode_cursor(
        "questions", uuid.uuid4(), utc_now(), uuid.uuid4(),
    )
    assert history(client, cursor=cursor).status_code == 422


def test_cursor_cannot_cross_resource_types(upload_setup):
    from backend.app.services.dashboard_pagination import encode_cursor

    client, db, store = upload_setup
    cursor = encode_cursor("frames", SESSION_ID, utc_now(), uuid.uuid4())
    assert history(client, cursor=cursor).status_code == 422
