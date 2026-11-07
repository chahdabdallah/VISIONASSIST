"""Opt-in real-model integration through the actual FastAPI routes."""

import os
from pathlib import Path
import uuid

import pytest

from backend.app.models.identity import Session
from backend.app.models.questions import Question
from backend.app.core.security import create_access_token
from backend.app.speech.engine import SpeechConfig
from backend.app.speech.process import SpeechProcess
from backend.app.speech.queue import SpeechQueue

from test_auth_api import auth_client
from test_question_upload_api import upload_setup, USER_ID, SESSION_ID
from test_question_maintenance import factory_for


pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_REAL_STT") != "1",
    reason="Opt-in real checkpoint and private recordings required.",
)


@pytest.mark.parametrize("language", ["en", "fr"])
def test_real_upload_transcription_and_polling(upload_setup, language):
    client, db, store = upload_setup
    root = Path.home() / "Desktop/VISIONASSIST-ai-models"
    sample = root / "demo-output" / f"input-{language}.wav"
    assert sample.is_file(), "Required private test recording is missing."

    db.get(Session, SESSION_ID).language = language
    db.commit()
    data = sample.read_bytes()
    request_id = str(uuid.uuid4())
    headers = {
        "Authorization": "Bearer " + create_access_token(USER_ID),
    }
    fields = {
        "session_id": str(SESSION_ID),
        "language": language,
        "client_request_id": request_id,
    }

    def upload():
        return client.post(
            "/api/v1/questions/audio",
            data=fields,
            files={"audio": ("question.wav", data, "audio/wav")},
            headers=headers,
        )

    response = upload()
    assert response.status_code == 202
    question_id = uuid.UUID(response.json()["question_id"])

    process = SpeechProcess(
        SpeechConfig(root / "whisper-small"), timeout_seconds=90,
    )
    queue = SpeechQueue(factory_for(db), process, store)
    try:
        assert queue.run_once() is True
        db.expire_all()
        question = db.get(Question, question_id)
        assert question.status == "retrieving"
        assert question.transcript and question.transcript.strip()
        assert question.transcription_metadata["engine"] == "faster-whisper"
        assert question.transcription_metadata["language"] == language

        status = client.get(
            f"/api/v1/questions/{question_id}", headers=headers,
        )
        assert status.status_code == 200
        assert status.json()["status"] == "retrieving"
        assert status.json()["transcript"] == question.transcript
        assert status.json()["answer_text"] is None

        retry = upload()
        assert retry.status_code == 202
        assert retry.json()["question_id"] == str(question_id)
        assert queue.run_once() is False
        db.refresh(question)
        assert question.attempt_count == 1
    finally:
        process.close()
