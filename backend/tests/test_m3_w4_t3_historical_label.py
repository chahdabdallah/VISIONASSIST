import io
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline


@pytest.mark.parametrize(
    "language,age,expected,unexpected",
    [
        ("en", 30, "earlier camera view", None),
        ("fr", 30, "vue précédente", None),
        ("en", 5, None, "earlier camera view"),
        ("fr", 5, None, "vue précédente"),
    ],
)
def test_vlm_historical_label(
    monkeypatch, language, age, expected, unexpected
):
    anchor = datetime(2026, 11, 11, tzinfo=timezone.utc)

    evidence = SimpleNamespace(
        image_bytes=b"test-image",
        captured_at=anchor - timedelta(seconds=age),
        ocr=[],
        objects=[],
        processing_status="pending",
    )

    pipeline = object.__new__(LocalAnswerPipeline)
    pipeline.model_name = "mock-qwen"
    pipeline.model_url = "http://127.0.0.1:11434"
    pipeline.model_timeout_seconds = 5
    pipeline._compact_image = lambda image: image

    model_result = {
        "response": json.dumps({
            "evidence": "EXIT is visible.",
            "uncertainty": "Other details are unclear.",
        }),
        "done_reason": "stop",
    }

    def mock_urlopen(*args, **kwargs):
        return io.BytesIO(json.dumps(model_result).encode("utf-8"))

    monkeypatch.setattr(
        "backend.app.ai.local_answer_pipeline.urllib.request.urlopen",
        mock_urlopen,
    )

    answer, uncertain, source = pipeline._generate_answer(
        "What color is the door?",
        language,
        [evidence],
        anchor,
    )

    assert source == "vlm"
    assert uncertain is True

    if expected:
        assert expected in answer
        assert (
            "current scene cannot be verified" in answer
            if language == "en"
            else "état actuel" in answer
        )

    if unexpected:
        assert unexpected not in answer
