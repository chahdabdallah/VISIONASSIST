"""Protected answer-audio delivery using synthetic fixtures."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from backend.app.core.security import create_access_token
from backend.app.models.identity import User
from backend.app.models.questions import Answer, Question
from database.base import utc_now

from test_question_upload_api import (
    auth_client,
    upload_setup,
    upload,
    wav_bytes,
    USER_ID,
)


def audio_request(client, question_id, user_id=USER_ID):
    headers = {}
    if user_id is not None:
        headers["Authorization"] = "Bearer " + create_access_token(user_id)
    return client.get(
        f"/api/v1/questions/{question_id}/audio",
        headers=headers,
    )


def completed_answer(setup):
    client, db, store = setup
    response = upload(client)
    assert response.status_code == 202
    question_id = uuid.UUID(response.json()["question_id"])

    question = db.get(Question, question_id)
    question.status = "completed"
    question.completed_at = utc_now()
    question.state_changed_at = question.completed_at

    data = wav_bytes()
    answer = Answer(
        question_id=question_id,
        answer_text="Synthetic test answer.",
        uncertain=True,
        audio_key=store.save(data),
        audio_mime_type="audio/wav",
        audio_expires_at=utc_now() + timedelta(minutes=5),
    )
    db.add(answer)
    db.commit()
    return question_id, answer, data


def test_pending_audio_returns_202(upload_setup):
    client, db, store = upload_setup
    submitted = upload(client)
    response = audio_request(client, submitted.json()["question_id"])

    assert response.status_code == 202
    assert response.content == b""
    assert response.headers["retry-after"] == "2"
    assert "no-store" in response.headers["cache-control"]


def test_completed_audio_delivered_privately(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    response = audio_request(client, question_id)

    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert answer.audio_key not in str(response.headers)


def test_audio_requires_authentication(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    assert audio_request(client, question_id, user_id=None).status_code == 401


def test_other_owner_cannot_read_audio(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    other = db.scalar(select(User).where(User.id != USER_ID))
    assert other is not None
    response = audio_request(client, question_id, user_id=other.id)
    assert response.status_code == 404
    assert response.content != data


def test_unknown_question_audio_is_404(upload_setup):
    client, db, store = upload_setup
    assert audio_request(client, uuid.uuid4()).status_code == 404


@pytest.mark.parametrize("state", ["failed", "canceled"])
def test_terminal_failure_has_no_audio(upload_setup, state):
    client, db, store = upload_setup
    submitted = upload(client)
    question_id = uuid.UUID(submitted.json()["question_id"])
    question = db.get(Question, question_id)
    question.status = state
    db.commit()
    assert audio_request(client, question_id).status_code == 409


@pytest.mark.parametrize("condition", ["expired", "deleted", "missing_expiry"])
def test_unavailable_audio_is_404(upload_setup, condition):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)

    if condition == "expired":
        answer.audio_expires_at = utc_now() - timedelta(seconds=1)
    elif condition == "deleted":
        answer.audio_deleted_at = utc_now()
    else:
        answer.audio_expires_at = None
    db.commit()

    assert audio_request(client, question_id).status_code == 404


def test_missing_file_is_404(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    store.delete(answer.audio_key)
    assert audio_request(client, question_id).status_code == 404


def test_invalid_storage_key_is_not_exposed(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    answer.audio_key = "../private-file.wav"
    db.commit()

    response = audio_request(client, question_id)
    assert response.status_code == 503
    assert "private-file" not in response.text


def test_wrong_declared_mime_is_rejected(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    answer.audio_mime_type = "text/html"
    db.commit()
    assert audio_request(client, question_id).status_code == 503


def test_corrupt_stored_audio_is_rejected(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    answer.audio_key = store.save(b"not-a-wav")
    db.commit()
    assert audio_request(client, question_id).status_code == 503

def test_poll_advertises_current_answer_audio(upload_setup):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    response = client.get(
        f"/api/v1/questions/{question_id}",
        headers={"Authorization": "Bearer " + create_access_token(USER_ID)},
    )
    assert response.status_code == 200
    assert response.json()["audio_url"] == (
        f"/api/v1/questions/{question_id}/audio"
    )


@pytest.mark.parametrize("condition", ["expired", "deleted"])
def test_poll_hides_unavailable_audio_url(upload_setup, condition):
    client, db, store = upload_setup
    question_id, answer, data = completed_answer(upload_setup)
    if condition == "expired":
        answer.audio_expires_at = utc_now() - timedelta(seconds=1)
    else:
        answer.audio_deleted_at = utc_now()
    db.commit()

    response = client.get(
        f"/api/v1/questions/{question_id}",
        headers={"Authorization": "Bearer " + create_access_token(USER_ID)},
    )
    assert response.status_code == 200
    assert response.json()["audio_url"] is None
