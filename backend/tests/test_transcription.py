"""STT adapter behavior without loading model weights."""

import io
from pathlib import Path
import threading
from types import SimpleNamespace
import wave

import pytest

from backend.app.services.audio_validation import AudioValidationError
from backend.app.speech.engine import (
    SpeechConfig, SpeechEngine, SpeechError, load_model,
)


def wav(silent=False):
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        sample = b"\x00\x00" if silent else b"\x00\x10"
        target.writeframes(sample * 16000)
    return output.getvalue()


class FakeModel:
    def __init__(self, text="Synthetic transcript.", detected_language="en"):
        self.text = text
        self.detected_language = detected_language
        self.calls = []

    def transcribe(self, source, **options):
        self.calls.append(options)
        segments = [] if not self.text else [
            SimpleNamespace(
                text=self.text,
                avg_logprob=-0.2,
                no_speech_prob=0.01,
            ),
        ]
        return iter(segments), SimpleNamespace(language=self.detected_language)


def engine_for(model):
    return SpeechEngine(
        SpeechConfig(Path("unused-test-model")),
        model_factory=lambda config: model,
    )


@pytest.mark.parametrize("language", ["en", "fr"])
def test_explicit_language_and_decoding_options(language):
    model = FakeModel()
    result = engine_for(model).transcribe(wav(), language)
    assert result.language == language
    assert model.calls[0]["language"] == language
    assert model.calls[0]["vad_filter"] is True
    assert model.calls[0]["task"] == "transcribe"
    assert model.calls[0]["condition_on_previous_text"] is False
    assert result.segment_count == 1
    assert result.elapsed_seconds >= 0
    assert result.mean_log_probability == -0.2


def test_model_loaded_once_for_repeated_calls():
    loads = []
    model = FakeModel()

    def factory(config):
        loads.append(True)
        return model

    engine = SpeechEngine(
        SpeechConfig(Path("unused")), model_factory=factory,
    )
    engine.transcribe(wav(), "en")
    engine.transcribe(wav(), "fr")
    assert loads == [True]
    assert len(model.calls) == 2


def test_french_diacritics_preserved():
    text = "Que dit le panneau près de Montréal ?"
    result = engine_for(FakeModel(text)).transcribe(wav(), "fr")
    assert result.text == text
    assert text not in repr(result)


def test_auto_language_detection_uses_whisper_detected_french():
    model = FakeModel("Que dit le panneau ?", detected_language="fr")
    result = engine_for(model).transcribe(wav(), "auto")

    assert model.calls[0]["language"] is None
    assert result.language == "fr"
    assert result.text == "Que dit le panneau ?"


def test_auto_language_detection_rejects_unsupported_language():
    with pytest.raises(SpeechError) as caught:
        engine_for(FakeModel(detected_language="de")).transcribe(wav(), "auto")
    assert caught.value.code == "STT_UNSUPPORTED_LANGUAGE"


@pytest.mark.parametrize("language", ["de", "", None])
def test_unsupported_language(language):
    with pytest.raises(SpeechError) as caught:
        engine_for(FakeModel()).transcribe(wav(), language)
    assert caught.value.code == "STT_UNSUPPORTED_LANGUAGE"


@pytest.mark.parametrize(
    "data",
    [b"", b"not-a-wav", wav(silent=True)],
    ids=["empty", "corrupt", "silence"],
)
def test_bad_audio_never_loads_model(data):
    loads = []
    engine = SpeechEngine(
        SpeechConfig(Path("unused")),
        model_factory=lambda config: loads.append(True),
    )
    with pytest.raises(AudioValidationError):
        engine.transcribe(data, "en")
    assert loads == []


def test_no_speech_result_is_not_fabricated():
    with pytest.raises(SpeechError) as caught:
        engine_for(FakeModel("")).transcribe(wav(), "fr")
    assert caught.value.code == "STT_NO_SPEECH"


def test_missing_checkpoint_has_safe_error(tmp_path):
    with pytest.raises(SpeechError) as caught:
        load_model(SpeechConfig(tmp_path))
    assert caught.value.code == "STT_MODEL_UNAVAILABLE"
    assert str(tmp_path) not in str(caught.value)


def test_model_failure_hides_details_and_allows_retry():
    calls = []

    def factory(config):
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError("PRIVATE_PATH")
        return FakeModel()

    engine = SpeechEngine(
        SpeechConfig(Path("unused")), model_factory=factory,
    )
    with pytest.raises(SpeechError) as caught:
        engine.transcribe(wav(), "en")
    assert str(caught.value) == "STT_INFERENCE_FAILED"
    assert engine.transcribe(wav(), "en").text
    assert len(calls) == 2


def test_cpu_concurrency_is_bounded():
    entered = threading.Event()
    release = threading.Event()
    errors = []

    class BlockingModel(FakeModel):
        def transcribe(self, source, **options):
            entered.set()
            if not release.wait(timeout=5):
                raise RuntimeError("Test timed out.")
            return super().transcribe(source, **options)

    engine = engine_for(BlockingModel())

    def first():
        try:
            engine.transcribe(wav(), "en")
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=first)
    thread.start()
    try:
        assert entered.wait(timeout=2)
        with pytest.raises(SpeechError) as caught:
            engine.transcribe(wav(), "fr")
        assert caught.value.code == "STT_BUSY"
    finally:
        release.set()
        thread.join(timeout=5)

    assert not thread.is_alive()
    assert errors == []


@pytest.mark.parametrize("threads", [0, 9])
def test_cpu_thread_limits(threads):
    with pytest.raises(ValueError):
        SpeechConfig(Path("unused"), cpu_threads=threads)


def test_unapproved_compute_type_rejected():
    with pytest.raises(ValueError):
        SpeechConfig(Path("unused"), compute_type="float32")



@pytest.mark.parametrize(
    "text",
    ["9, " * 20, "bonjour " * 10],
    ids=["repeated-numbers", "repeated-word"],
)
def test_repetitive_decoder_output_rejected(text):
    with pytest.raises(SpeechError) as caught:
        engine_for(FakeModel(text)).transcribe(wav(), "fr")
    assert caught.value.code == "STT_INVALID_RESULT"


def test_normal_french_survives_repetition_guard():
    text = "Que dit ce panneau ?"
    assert engine_for(FakeModel(text)).transcribe(wav(), "fr").text == text
