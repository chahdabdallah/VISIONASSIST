import io
import json
import wave
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.app.ai import local_answer_pipeline as module


def make_pipeline():
    pipeline = module.LocalAnswerPipeline.__new__(
        module.LocalAnswerPipeline
    )
    pipeline.model_url = "http://127.0.0.1:11434"
    pipeline.model_name = "test-vlm"
    pipeline.model_timeout_seconds = 1
    pipeline._answer_from_ocr = lambda *args: None
    pipeline._compact_image = lambda image: b"test"
    return pipeline


def make_evidence():
    return SimpleNamespace(
        image_bytes=b"test",
        ocr=[],
        objects=[],
        captured_at=datetime.now(timezone.utc),
    )


def test_vlm_rejects_oversized_response(monkeypatch):
    pipeline = make_pipeline()

    class OversizedResponse(io.BytesIO):
        pass

    monkeypatch.setattr(
        module.urllib.request,
        "urlopen",
        lambda *args, **kwargs: OversizedResponse(
            b"x" * (256 * 1024 + 1)
        ),
    )

    with pytest.raises(
        RuntimeError, match="ANSWER_MODEL_INVALID_RESULT"
    ):
        pipeline._generate_answer(
            "What is visible?",
            "en",
            [make_evidence()],
            datetime.now(timezone.utc),
        )


def test_vlm_accepts_valid_bounded_response(monkeypatch):
    pipeline = make_pipeline()

    response = {
        "response": json.dumps({
            "evidence": "A table is visible.",
            "uncertainty": "The room beyond is not visible.",
        }),
        "done_reason": "stop",
    }

    monkeypatch.setattr(
        module.urllib.request,
        "urlopen",
        lambda *args, **kwargs: io.BytesIO(
            json.dumps(response).encode("utf-8")
        ),
    )

    answer, uncertain, source = pipeline._generate_answer(
        "What is visible?",
        "en",
        [make_evidence()],
        datetime.now(timezone.utc),
    )

    assert "A table is visible." in answer
    assert uncertain is True
    assert source == "vlm"


def test_tts_rejects_oversized_wav():
    pipeline = make_pipeline()
    pipeline._speech_segments = (
        lambda answer, language, evidence: [(answer, language)]
    )

    class FakeVoice:
        def synthesize_wav(self, text, destination):
            destination.setnchannels(1)
            destination.setsampwidth(2)
            destination.setframerate(16000)
            destination.writeframes(
                b"\x00" * (11 * 1024 * 1024)
            )

    pipeline._load_voice = lambda language: FakeVoice()

    with pytest.raises(
        RuntimeError, match="ANSWER_AUDIO_INVALID"
    ):
        pipeline._synthesize("Hello", "en", [])


def test_tts_accepts_small_valid_wav():
    pipeline = make_pipeline()
    pipeline._speech_segments = (
        lambda answer, language, evidence: [(answer, language)]
    )

    class FakeVoice:
        def synthesize_wav(self, text, destination):
            destination.setnchannels(1)
            destination.setsampwidth(2)
            destination.setframerate(16000)
            destination.writeframes(b"\x00" * 3200)

    pipeline._load_voice = lambda language: FakeVoice()

    result = pipeline._synthesize("Hello", "en", [])

    with wave.open(io.BytesIO(result), "rb") as audio:
        assert audio.getnchannels() == 1
        assert audio.getsampwidth() == 2
        assert audio.getnframes() == 1600
