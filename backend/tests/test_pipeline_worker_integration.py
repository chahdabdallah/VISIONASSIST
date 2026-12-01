"""Integration test for the persisted AI worker's failure recovery."""

import asyncio
import importlib
from types import SimpleNamespace


def test_question_worker_recovers_after_three_failures(monkeypatch):
    module = importlib.import_module(
        "backend.app.ai.question_pipeline"
    )

    settings = SimpleNamespace(
        question_model_directory=None,
        model_service_url=None,
        question_vlm_model="test-model",
        question_answer_timeout_seconds=30,
        question_answer_audio_retention_seconds=3600,
        question_evidence_timeout_seconds=30,
        camera_frame_freshness_seconds=120,
    )

    monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(module, "get_engine", lambda: object())
    monkeypatch.setattr(
        module, "sessionmaker", lambda **kwargs: object()
    )
    monkeypatch.setattr(
        module, "default_audio_root", lambda: "test-audio"
    )
    monkeypatch.setattr(
        module, "PrivateAudioStore", lambda *a, **k: object()
    )
    monkeypatch.setattr(
        module, "LocalAnswerPipeline", lambda *a, **k: object()
    )
    monkeypatch.setattr(
        module, "M2RetrievalAdapter", lambda: object()
    )
    monkeypatch.setattr(
        module, "_model_directory", lambda settings: "test-models"
    )

    class FakeQueue:
        def __init__(self, *args, **kwargs):
            self.attempts = 0
            self.recovered = asyncio.Event()

        async def run_once(self):
            self.attempts += 1

            if self.attempts <= 3:
                raise RuntimeError("simulated worker failure")

            if self.attempts == 4:
                self.recovered.set()
                return True

            return False

    queue = FakeQueue()
    monkeypatch.setattr(
        module, "RetrievalQueue", lambda *a, **k: queue
    )

    async def scenario():
        app = SimpleNamespace(state=SimpleNamespace())

        async with module.question_pipeline(app):
            await asyncio.wait_for(
                queue.recovered.wait(), timeout=5
            )

            # Allow the worker to record its success.
            await asyncio.sleep(0)

            monitor = app.state.question_pipeline_health

            assert queue.attempts >= 4
            assert monitor.failed_iterations == 3
            assert monitor.completed_iterations >= 1
            assert monitor.consecutive_failures == 0
            assert monitor.status == "ready"

        assert app.state.question_pipeline_status == "stopped"

    asyncio.run(scenario())
