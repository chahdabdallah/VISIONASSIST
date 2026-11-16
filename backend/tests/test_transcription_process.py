"""STT process controls; controlled transport plus a real child failure."""

import hashlib
from pathlib import Path
import time
from types import SimpleNamespace
import uuid

import pytest

from backend.app.speech.engine import SpeechConfig, SpeechError, Transcript
from backend.app.speech.jobs import SpeechJob
from backend.app.speech.process import SpeechProcess


def job():
    return SpeechJob(
        question_id=uuid.uuid4(),
        worker_id=uuid.uuid4(),
        language="en",
        audio_key="synthetic-private-key",
        audio_sha256=hashlib.sha256(b"synthetic-audio").hexdigest(),
    )


class Store:
    def read_bounded(self, key, *, max_bytes):
        assert max_bytes == 1024 * 1024
        return b"synthetic-audio"


def transcript():
    return Transcript(
        text="Synthetic question?",
        language="en",
        elapsed_seconds=0.1,
        model_revision="synthetic",
        compute_type="int8",
        segment_count=1,
        mean_log_probability=-0.2,
        mean_no_speech_probability=0.01,
    )


class Connection:
    def __init__(self, ready):
        self.ready = ready
        self.sent = []

    def send(self, message):
        self.sent.append(message)

    def poll(self, timeout):
        if not self.ready:
            time.sleep(min(timeout, 0.01))
        return self.ready

    def recv(self):
        return "ok", transcript()


class ControlledProcess(SpeechProcess):
    def __init__(self, *, ready=True):
        super().__init__(SpeechConfig(Path("unused")), timeout_seconds=1)
        self.connection = Connection(ready)
        self.starts = 0
        self.discards = 0

    def _start(self):
        if self._process is None:
            self.starts += 1
            self._process = SimpleNamespace(is_alive=lambda: True)
            self._connection = self.connection

    def _discard(self):
        self.discards += 1
        self._process = None
        self._connection = None


def test_success_releases_model_process_when_memory_is_low(monkeypatch):
    monkeypatch.setattr("backend.app.core.memory.memory_is_low", lambda *a: True)
    worker = ControlledProcess()
    try:
        for _ in range(2):
            result = worker.transcribe_job(
                job(), Store(), still_authorized=lambda: True,
            )
            assert result.text == "Synthetic question?"
        assert worker.starts == 2
        assert worker.discards == 2
    finally:
        worker.close()


def test_model_stays_loaded_between_questions_when_memory_allows(monkeypatch):
    monkeypatch.setattr("backend.app.core.memory.memory_is_low", lambda *a: False)
    worker = ControlledProcess()
    try:
        for _ in range(3):
            worker.transcribe_job(job(), Store(), still_authorized=lambda: True)
        assert worker.starts == 1
        assert worker.discards == 0
    finally:
        worker.close()


def test_timeout_discards_process():
    worker = ControlledProcess(ready=False)
    started = time.monotonic()
    with pytest.raises(SpeechError) as caught:
        worker.transcribe_job(job(), Store(), still_authorized=lambda: True)
    assert caught.value.code == "STT_TIMEOUT"
    assert worker.discards == 1
    assert time.monotonic() - started < 3


def test_canceled_before_start_never_reads_audio():
    class ForbiddenStore:
        def read_bounded(self, *args, **kwargs):
            pytest.fail("Canceled work read private audio.")

    worker = ControlledProcess()
    with pytest.raises(SpeechError) as caught:
        worker.transcribe_job(
            job(), ForbiddenStore(), still_authorized=lambda: False,
        )
    assert caught.value.code == "STT_CANCELED"
    assert worker.starts == 0


def test_cancellation_during_processing_discards_child():
    worker = ControlledProcess(ready=False)
    checks = iter([True, False])
    with pytest.raises(SpeechError) as caught:
        worker.transcribe_job(
            job(), Store(), still_authorized=lambda: next(checks),
        )
    assert caught.value.code == "STT_CANCELED"
    assert worker.discards == 1


def test_modified_private_audio_rejected_before_start():
    from dataclasses import replace

    worker = ControlledProcess()
    with pytest.raises(SpeechError) as caught:
        worker.transcribe_job(
            replace(job(), audio_sha256="0" * 64),
            Store(), still_authorized=lambda: True,
        )
    assert caught.value.code == "STT_INVALID_AUDIO"
    assert worker.starts == 0


def test_missing_audio_hides_storage_details():
    class MissingStore:
        def read_bounded(self, *args, **kwargs):
            raise FileNotFoundError("PRIVATE_PATH")

    worker = ControlledProcess()
    with pytest.raises(SpeechError) as caught:
        worker.transcribe_job(
            job(), MissingStore(), still_authorized=lambda: True,
        )
    assert str(caught.value) == "STT_INPUT_UNAVAILABLE"
    assert worker.starts == 0


def test_concurrent_parent_request_rejected():
    worker = ControlledProcess()
    worker._lock.acquire()
    try:
        with pytest.raises(SpeechError) as caught:
            worker.transcribe_job(
                job(), Store(), still_authorized=lambda: True,
            )
        assert caught.value.code == "STT_BUSY"
    finally:
        worker._lock.release()


def test_real_child_reports_missing_model(tmp_path):
    from dataclasses import replace
    from test_transcription import wav

    data = wav()

    class AudioStore:
        def read_bounded(self, key, *, max_bytes):
            return data

    worker = SpeechProcess(
        SpeechConfig(tmp_path / "missing-model"), timeout_seconds=15,
    )
    try:
        with pytest.raises(SpeechError) as caught:
            worker.transcribe_job(
                replace(job(), audio_sha256=hashlib.sha256(data).hexdigest()),
                AudioStore(), still_authorized=lambda: True,
            )
        assert caught.value.code == "STT_MODEL_UNAVAILABLE"
        assert worker._process is None
    finally:
        worker.close()
