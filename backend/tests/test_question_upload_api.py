import io
import math
import struct
import uuid
import wave

import pytest
from sqlalchemy import select

from backend.app.api.questions import get_audio_store
from backend.app.core.security import create_access_token
from backend.app.main import app
from backend.app.models.identity import Session
from backend.app.models.questions import Question
from backend.app.services.audio_storage import PrivateAudioStore
from database.session import get_session

from test_auth_api import auth_client, USER_ID, SESSION_ID


def wav_bytes(silent=False):
    output = io.BytesIO()
    pcm = b"".join(
        struct.pack(
            "<h",
            0 if silent else int(
                10000 * math.sin(2 * math.pi * 440 * index / 16000)
            ),
        )
        for index in range(16000)
    )
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(pcm)
    return output.getvalue()


@pytest.fixture
def upload_setup(auth_client, tmp_path):
    provider = app.dependency_overrides[get_session]
    generator = provider()
    db = next(generator)
    store = PrivateAudioStore(tmp_path / "private-audio")
    app.dependency_overrides[get_audio_store] = lambda: store

    session = db.get(Session, SESSION_ID)
    session.status = "active"
    session.stop_requested_at = None
    db.commit()

    try:
        yield auth_client, db, store
    finally:
        app.dependency_overrides.pop(get_audio_store, None)
        generator.close()


def upload(client, *, request_id=None, session_id=SESSION_ID,
           language="en", audio=None, authenticated=True):
    headers = {}
    if authenticated:
        headers["Authorization"] = "Bearer " + create_access_token(USER_ID)
    return client.post(
        "/api/v1/questions/audio",
        headers=headers,
        data={
            "session_id": str(session_id),
            "client_request_id": str(request_id or uuid.uuid4()),
            "language": language,
        },
        files={
            "audio": (
                "../../untrusted.wav",
                wav_bytes() if audio is None else audio,
                "audio/wav",
            ),
        },
    )


def test_upload_persists_queued_question(upload_setup):
    client, db, store = upload_setup
    response = upload(client)
    assert response.status_code == 202, response.text
    body = response.json()
    assert set(body) == {
        "question_id", "session_id", "status", "language", "created_at",
    }
    assert body["status"] == "queued"
    assert body["session_id"] == str(SESSION_ID)
    assert body["created_at"].endswith("Z")

    db.expire_all()
    question = db.get(Question, uuid.UUID(body["question_id"]))
    assert question.transcript is None
    assert question.input_audio_key
    assert store.read(question.input_audio_key).startswith(b"RIFF")
    assert question.input_audio_key not in response.text


def test_auto_language_upload_is_resolved_by_speech_worker(upload_setup):
    client, db, store = upload_setup
    request_id = uuid.uuid4()
    response = upload(client, language="auto", request_id=request_id)
    assert response.status_code == 202
    assert response.json()["language"] == "auto"

    question = db.get(Question, uuid.UUID(response.json()["question_id"]))
    assert question.language == "en"  # Supported placeholder before STT.
    assert question.transcription_metadata == {"requested_language": "auto"}

    retry = upload(client, language="auto", request_id=request_id)
    assert retry.status_code == 202
    assert retry.json() == response.json()


def test_matching_retry_returns_same_job(upload_setup):
    client, db, store = upload_setup
    request_id = uuid.uuid4()
    first = upload(client, request_id=request_id)
    second = upload(client, request_id=request_id)
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()

    rows = db.scalars(select(Question).where(
        Question.user_id == USER_ID,
        Question.session_id == SESSION_ID,
        Question.client_request_id == request_id,
    )).all()
    assert len(rows) == 1
    assert len(list(store.root.iterdir())) == 1


def test_changed_input_conflicts(upload_setup):
    client, db, store = upload_setup
    request_id = uuid.uuid4()
    assert upload(client, request_id=request_id).status_code == 202
    response = upload(client, request_id=request_id, language="fr")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert len(list(store.root.iterdir())) == 1


def test_upload_requires_authentication(upload_setup):
    client, db, store = upload_setup
    assert upload(client, authenticated=False).status_code == 401
    assert list(store.root.iterdir()) == []


def test_unknown_session_rejected(upload_setup):
    client, db, store = upload_setup
    assert upload(client, session_id=uuid.uuid4()).status_code == 404
    assert list(store.root.iterdir()) == []


@pytest.mark.parametrize("status", ["created", "stopping", "stopped", "failed"])
def test_inactive_session_rejected(upload_setup, status):
    client, db, store = upload_setup
    session = db.get(Session, SESSION_ID)
    session.status = status
    db.commit()
    response = upload(client)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INACTIVE_SESSION"
    assert list(store.root.iterdir()) == []


def test_silence_rejected_before_storage(upload_setup):
    client, db, store = upload_setup
    response = upload(client, audio=wav_bytes(silent=True))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SILENT_AUDIO"
    assert list(store.root.iterdir()) == []


def test_corrupt_audio_rejected(upload_setup):
    client, db, store = upload_setup
    response = upload(client, audio=b"not-a-wave")
    assert response.status_code == 422
    assert list(store.root.iterdir()) == []

def test_poll_queued_question_has_no_fabricated_answer(upload_setup):
    client, db, store = upload_setup
    submitted = upload(client)
    assert submitted.status_code == 202
    question_id = submitted.json()["question_id"]

    response = client.get(
        f"/api/v1/questions/{question_id}",
        headers={"Authorization": "Bearer " + create_access_token(USER_ID)},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body) == {
        "question_id", "session_id", "status", "language",
        "transcript", "answer_text", "uncertain", "evidence_frame_ids",
        "audio_url", "created_at", "completed_at", "error",
    }
    assert body["question_id"] == question_id
    assert body["status"] == "queued"
    assert body["transcript"] is None
    assert body["answer_text"] is None
    assert body["uncertain"] is None
    assert body["evidence_frame_ids"] == []
    assert body["audio_url"] is None
    assert body["completed_at"] is None
    assert body["error"] is None
    assert body["created_at"].endswith("Z")

    question = db.get(Question, uuid.UUID(question_id))
    assert question.input_audio_key not in response.text
    assert question.input_sha256 not in response.text


def test_poll_requires_authentication(upload_setup):
    client, db, store = upload_setup
    submitted = upload(client)
    question_id = submitted.json()["question_id"]
    response = client.get(f"/api/v1/questions/{question_id}")
    assert response.status_code == 401


def test_poll_wrong_owner_is_not_found(upload_setup):
    from backend.app.models.identity import User

    client, db, store = upload_setup
    submitted = upload(client)
    question_id = submitted.json()["question_id"]

    other = db.scalar(select(User).where(User.id != USER_ID))
    assert other is not None

    response = client.get(
        f"/api/v1/questions/{question_id}",
        headers={"Authorization": "Bearer " + create_access_token(other.id)},
    )
    assert response.status_code == 404
    assert "input_audio_key" not in response.text


def test_poll_unknown_question(upload_setup):
    client, db, store = upload_setup
    response = client.get(
        f"/api/v1/questions/{uuid.uuid4()}",
        headers={"Authorization": "Bearer " + create_access_token(USER_ID)},
    )
    assert response.status_code == 404


def test_poll_invalid_uuid(upload_setup):
    client, db, store = upload_setup
    response = client.get(
        "/api/v1/questions/not-a-uuid",
        headers={"Authorization": "Bearer " + create_access_token(USER_ID)},
    )
    assert response.status_code == 422

def test_wrong_session_owner_cannot_upload(upload_setup):
    from backend.app.models.identity import User

    client, db, store = upload_setup
    other = db.scalar(select(User).where(User.id != USER_ID))
    assert other is not None
    session = db.get(Session, SESSION_ID)
    session.user_id = other.id
    db.commit()

    response = upload(client)
    assert response.status_code == 404
    assert list(store.root.iterdir()) == []


def test_oversized_upload_rejected_without_storage(upload_setup):
    client, db, store = upload_setup
    response = upload(client, audio=b"x" * (1048576 + 1))
    assert response.status_code == 413
    assert list(store.root.iterdir()) == []


def test_unsupported_language_rejected_without_storage(upload_setup):
    client, db, store = upload_setup
    response = upload(client, language="de")
    assert response.status_code == 422
    assert list(store.root.iterdir()) == []


def test_malformed_multipart_rejected_without_storage(upload_setup):
    client, db, store = upload_setup
    response = client.post(
        "/api/v1/questions/audio",
        headers={
            "Authorization": "Bearer " + create_access_token(USER_ID),
            "Content-Type": "multipart/form-data; boundary=broken",
        },
        content=b"not-a-valid-multipart-body",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_MULTIPART"
    assert list(store.root.iterdir()) == []


def test_stop_marker_blocks_upload_even_if_session_says_active(upload_setup):
    from database.base import utc_now

    client, db, store = upload_setup
    session = db.get(Session, SESSION_ID)
    session.stop_requested_at = utc_now()
    db.commit()

    response = upload(client)
    assert response.status_code == 409
    assert list(store.root.iterdir()) == []
