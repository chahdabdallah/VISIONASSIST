import asyncio
from pathlib import Path
from types import SimpleNamespace

from backend.app.ai import local_answer_pipeline as module


def test_answer_pipeline_calls_isolated_tts(monkeypatch):
    calls = []

    pipeline = module.LocalAnswerPipeline.__new__(
        module.LocalAnswerPipeline
    )
    pipeline.model_directory = Path("test-models")
    pipeline.audio_store = SimpleNamespace(
        save=lambda audio: "saved-audio",
        delete=lambda key: calls.append(("delete", key)),
    )

    pipeline._read_question = lambda job: {
        "transcript": "What is visible?",
        "language": "en",
        "anchor": None,
    }

    pipeline._generate_answer = (
        lambda *args: ("A table is visible.", False, "vlm")
    )

    pipeline._begin_synthesis = (
        lambda *args: calls.append(("begin",))
    )

    pipeline._complete = (
        lambda *args: calls.append(("complete",))
    )

    pipeline._fail = (
        lambda *args: calls.append(("fail",))
    )

    pipeline._speech_segments = (
        lambda *args: [("A table is visible.", "en")]
    )

    def forbidden_synthesis(*args):
        raise AssertionError(
            "Old synchronous TTS must not execute"
        )

    pipeline._synthesize = forbidden_synthesis

    async def fake_isolated_tts(
        model_directory,
        segments,
        *,
        timeout_seconds,
    ):
        calls.append((
            "isolated",
            str(model_directory),
            segments,
            timeout_seconds,
        ))
        return b"fake-wav-bytes"

    monkeypatch.setattr(
        module,
        "synthesize_isolated",
        fake_isolated_tts,
    )

    job = SimpleNamespace(question_id="test-question")
    selection = SimpleNamespace(evidence=[])

    asyncio.run(pipeline.process(job, selection))

    assert (
        "isolated",
        "test-models",
        [("A table is visible.", "en")],
        180,
    ) in calls

    assert ("complete",) in calls
    assert ("fail",) not in calls
