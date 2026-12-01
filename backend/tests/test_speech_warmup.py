"""Whisper is loaded when the speech worker starts, not at the first question."""
import multiprocessing
import threading
from pathlib import Path

from backend.app.speech import process as speech_process
from backend.app.speech.engine import SpeechConfig, SpeechEngine


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **options):
        self.calls.append(options)
        return iter(()), None


def test_engine_warm_up_loads_and_runs_the_model_once():
    loads = []

    def factory(config):
        model = FakeModel()
        loads.append(model)
        return model

    engine = SpeechEngine(SpeechConfig(Path("unused")), model_factory=factory)
    engine.warm_up()
    engine.warm_up()
    assert len(loads) == 1 and len(loads[0].calls) == 2


def test_child_answers_warmup_message(monkeypatch):
    warmed = []

    class FakeEngine:
        def __init__(self, config):
            pass

        def warm_up(self):
            warmed.append(True)

    monkeypatch.setattr(speech_process, "SpeechEngine", FakeEngine)
    parent, child = multiprocessing.Pipe()
    thread = threading.Thread(target=speech_process.serve, args=(child, None), daemon=True)
    thread.start()
    parent.send("warmup")
    assert parent.poll(5)
    assert parent.recv() == ("ok", None)
    parent.send(None)
    thread.join(5)
    assert warmed == [True]


def test_short_questions_use_a_narrow_beam():
    assert SpeechEngine.BEAM_SIZE <= 2
