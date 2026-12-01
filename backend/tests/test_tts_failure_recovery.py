import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.ai import local_answer_pipeline as module


@pytest.mark.parametrize(
    "error_code",
    ["ANSWER_AUDIO_UNAVAILABLE", "ANSWER_AUDIO_INVALID"],
)
def test_isolated_tts_failure_does_not_complete_question(
    monkeypatch, error_code
):
    calls = []

    pipeline = module.LocalAnswerPipeline.__new__(
        module.LocalAnswerPipeline
    )
    pipeline.model_directory = Path("test-models")

    pipeline.audio_store = SimpleNamespace(
        save=lambda audio: calls.append("saved"),
        delete=lambda key: calls.append("deleted"),
    )

    pipeline._read_question = lambda job: {
        "transcript": "Describe this image.",
        "language": "en",
        "anchor": None,
    }

    pipeline._generate_answer = (
        lambda *args: ("A table is visible.", True, "vlm")
    )

    pipeline._begin_synthesis = (
        lambda *args: calls.append("synthesizing")
    )

    pipeline._speech_segments = (
        lambda *args: [("A table is visible.", "en")]
    )

    pipeline._complete = (
        lambda *args: calls.append("completed")
    )

    pipeline._fail = (
        lambda job, code: calls.append(("failed", code))
    )

    async def failing_tts(*args, **kwargs):
        raise RuntimeError(error_code)

    monkeypatch.setattr(
        module, "synthesize_isolated", failing_tts
    )

    job = SimpleNamespace(question_id="test-question")
    selection = SimpleNamespace(evidence=[])

    asyncio.run(pipeline.process(job, selection))

    assert "synthesizing" in calls
    assert ("failed", error_code) in calls
    assert "completed" not in calls
    assert "saved" not in calls
