"""Task 52: production VLM response validation regression tests."""

import io
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline


NOW = datetime(2026, 11, 11, 12, tzinfo=timezone.utc)


def make_pipeline(monkeypatch, response, done_reason="stop"):
    pipeline = object.__new__(LocalAnswerPipeline)
    pipeline.model_name = "test-model"
    pipeline.model_url = "http://localhost:11434"
    pipeline.model_timeout_seconds = 10

    monkeypatch.setattr(
        pipeline, "_compact_image", lambda image: b"test-image"
    )
    monkeypatch.setattr(
        pipeline, "_answer_from_ocr", lambda *args: None
    )

    def fake_urlopen(request, timeout=None):
        payload = {
            "response": json.dumps(response),
            "done_reason": done_reason,
        }
        return io.BytesIO(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(
        "backend.app.ai.local_answer_pipeline.urllib.request.urlopen",
        fake_urlopen,
    )
    return pipeline


def make_evidence():
    return [SimpleNamespace(
        image_bytes=b"test-image",
        captured_at=NOW,
        ocr=(),
        objects=(),
    )]


@pytest.mark.parametrize("response", [
    {"evidence": "Visible road.", "uncertainty": ""},
    {"evidence": "Visible road.", "uncertainty": "   "},
    {"evidence": "Visible road."},
    {"evidence": "", "uncertainty": "Traffic unknown."},
    {"evidence": "Visible road.", "uncertainty": None},
])
def test_invalid_vlm_fields_are_rejected(monkeypatch, response):
    pipeline = make_pipeline(monkeypatch, response)

    with pytest.raises(
        RuntimeError, match="ANSWER_MODEL_INVALID_RESULT"
    ):
        pipeline._generate_answer(
            "Is it safe to cross?",
            "en",
            make_evidence(),
            NOW,
        )


def test_truncated_vlm_response_is_rejected(monkeypatch):
    pipeline = make_pipeline(
        monkeypatch,
        {
            "evidence": "A road is visible.",
            "uncertainty": "Traffic cannot be verified.",
        },
        done_reason="length",
    )

    with pytest.raises(
        RuntimeError, match="ANSWER_MODEL_INVALID_RESULT"
    ):
        pipeline._generate_answer(
            "Is it safe to cross?",
            "en",
            make_evidence(),
            NOW,
        )


@pytest.mark.parametrize("language", ["en", "fr"])
def test_valid_vlm_response_is_accepted(monkeypatch, language):
    pipeline = make_pipeline(
        monkeypatch,
        {
            "evidence": "A marked crossing is visible.",
            "uncertainty": "Current traffic is unknown.",
        },
    )

    answer, uncertain, source = pipeline._generate_answer(
        "Is it safe to cross?",
        language,
        make_evidence(),
        NOW,
    )

    assert "A marked crossing is visible." in answer
    assert "Current traffic is unknown." in answer
    assert uncertain is True
    assert source == "vlm"


def test_invalid_answer_stops_before_speech_synthesis(monkeypatch):
    import asyncio

    pipeline = object.__new__(LocalAnswerPipeline)
    failed_codes = []
    synthesis_calls = []

    monkeypatch.setattr(
        pipeline,
        "_read_question",
        lambda job: {
            "transcript": "Is it safe to cross?",
            "language": "en",
            "anchor": NOW,
        },
    )

    def invalid_answer(*args):
        raise RuntimeError("ANSWER_MODEL_INVALID_RESULT")

    monkeypatch.setattr(
        pipeline, "_generate_answer", invalid_answer
    )

    monkeypatch.setattr(
        pipeline,
        "_begin_synthesis",
        lambda *args: synthesis_calls.append("started"),
    )

    monkeypatch.setattr(
        pipeline,
        "_fail",
        lambda job, code: failed_codes.append(code),
    )

    job = SimpleNamespace(question_id="task52-test")
    selection = SimpleNamespace(evidence=[object()])

    asyncio.run(pipeline.process(job, selection))

    assert failed_codes == ["ANSWER_MODEL_INVALID_RESULT"]
    assert synthesis_calls == []
