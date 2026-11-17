import io
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline


@pytest.mark.parametrize(
    "fields",
    [
        {"evidence": "EXIT", "uncertainty": ""},
        {"evidence": "EXIT", "uncertainty": False},
        {"evidence": "EXIT", "uncertainty": "   "},
        {"evidence": "EXIT"},
    ],
)
def test_malformed_uncertainty_rejected(monkeypatch, fields):
    anchor = datetime(2026, 11, 11, tzinfo=timezone.utc)

    evidence = SimpleNamespace(
        image_bytes=b"test-image",
        captured_at=anchor,
        ocr=[],
        objects=[],
        processing_status="pending",
    )

    pipeline = object.__new__(LocalAnswerPipeline)
    pipeline.model_name = "mock-qwen"
    pipeline.model_url = "http://127.0.0.1:11434"
    pipeline.model_timeout_seconds = 5
    pipeline._compact_image = lambda image: image

    result = {
        "response": json.dumps(fields),
        "done_reason": "stop",
    }

    monkeypatch.setattr(
        "backend.app.ai.local_answer_pipeline.urllib.request.urlopen",
        lambda *args, **kwargs: io.BytesIO(
            json.dumps(result).encode("utf-8")
        ),
    )

    with pytest.raises(
        RuntimeError, match="ANSWER_MODEL_INVALID_RESULT"
    ):
        pipeline._generate_answer(
            "What color is the door?",
            "fr",
            [evidence],
            anchor,
        )
