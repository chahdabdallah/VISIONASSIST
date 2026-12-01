"""Reusable, serialized faster-whisper inference."""

from dataclasses import dataclass, field
import hashlib
from itertools import groupby
import re
import io
import math
from pathlib import Path
import threading
import time

from backend.app.services.audio_validation import validate_wav


MODEL_REVISION = "536b0662742c02347bc0e980a01041f333bce120"
MODEL_SHA256 = "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"


class SpeechError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class SpeechConfig:
    model_directory: Path = field(repr=False)
    cpu_threads: int = 4
    compute_type: str = "int8"

    def __post_init__(self):
        if not 1 <= self.cpu_threads <= 8:
            raise ValueError("Invalid speech CPU thread count.")
        if self.compute_type != "int8":
            raise ValueError("This checkpoint configuration requires int8.")


@dataclass(frozen=True)
class Transcript:
    text: str = field(repr=False)
    language: str
    elapsed_seconds: float
    model_revision: str
    compute_type: str
    segment_count: int
    mean_log_probability: float
    mean_no_speech_probability: float


def load_model(config):
    try:
        root = Path(config.model_directory)
        for name in (
            "model.bin", "config.json", "tokenizer.json", "vocabulary.txt",
        ):
            if not (root / name).is_file():
                raise SpeechError("STT_MODEL_UNAVAILABLE")

        digest = hashlib.sha256()
        with (root / "model.bin").open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != MODEL_SHA256:
            raise SpeechError("STT_MODEL_CHECKSUM_MISMATCH")

        from faster_whisper import WhisperModel

        return WhisperModel(
            str(root),
            device="cpu",
            compute_type=config.compute_type,
            cpu_threads=config.cpu_threads,
            num_workers=1,
            local_files_only=True,
        )
    except SpeechError:
        raise
    except Exception:
        raise SpeechError("STT_MODEL_UNAVAILABLE") from None


class SpeechEngine:
    # Short spoken questions: a 2-wide beam is ~2x faster than 5 on CPU with
    # the same transcript for typical one-sentence questions.
    BEAM_SIZE = 2

    def __init__(self, config, *, model_factory=load_model):
        self.config = config
        self._factory = model_factory
        self._model = None
        self._lock = threading.Lock()

    def warm_up(self):
        """Load Whisper and run it once so the first question is fast."""
        import numpy as np

        with self._lock:
            if self._model is None:
                self._model = self._factory(self.config)
            tone = (0.05 * np.sin(np.linspace(0, 2 * np.pi * 440, 16000))).astype(np.float32)
            segments, _ = self._model.transcribe(
                tone, language="en", task="transcribe", beam_size=1,
                temperature=0, condition_on_previous_text=False, vad_filter=False,
            )
            for _ in segments:
                pass

    def transcribe(self, wav_bytes, language):
        if language not in {"en", "fr", "auto"}:
            raise SpeechError("STT_UNSUPPORTED_LANGUAGE")

        # Revalidate private saved input before any inference.
        validated = validate_wav(wav_bytes, "audio/wav")

        if not self._lock.acquire(blocking=False):
            raise SpeechError("STT_BUSY")

        started = time.monotonic()
        try:
            if self._model is None:
                self._model = self._factory(self.config)

            segments, info = self._model.transcribe(
                io.BytesIO(validated.wav_bytes),
                language=None if language == "auto" else language,
                task="transcribe",
                beam_size=self.BEAM_SIZE,
                temperature=0,
                condition_on_previous_text=False,
                vad_filter=True,
            )

            texts = []
            log_probabilities = []
            no_speech_probabilities = []
            for index, segment in enumerate(segments):
                if index >= 256:
                    raise SpeechError("STT_INVALID_RESULT")
                log_probability = float(segment.avg_logprob)
                no_speech_probability = float(segment.no_speech_prob)
                if (
                    not math.isfinite(log_probability)
                    or not math.isfinite(no_speech_probability)
                    or not 0 <= no_speech_probability <= 1
                    or not isinstance(segment.text, str)
                ):
                    raise SpeechError("STT_INVALID_RESULT")
                if segment.text.strip():
                    texts.append(segment.text.strip())
                    log_probabilities.append(log_probability)
                    no_speech_probabilities.append(no_speech_probability)

            text = " ".join(texts)
            if not text:
                raise SpeechError("STT_NO_SPEECH")
            # Reject obvious decoder loops; do not invent a replacement.
            tokens = re.findall(r"\w+", text.casefold())
            if any(
                sum(1 for _ in repeated) >= 8
                for _, repeated in groupby(tokens)
            ):
                raise SpeechError("STT_INVALID_RESULT")

            if len(text) > 8000:
                raise SpeechError("STT_INVALID_RESULT")

            detected_language = (
                getattr(info, "language", None) if language == "auto" else language
            )
            if detected_language not in {"en", "fr"}:
                raise SpeechError("STT_UNSUPPORTED_LANGUAGE")

            return Transcript(
                text=text,
                language=detected_language,
                elapsed_seconds=time.monotonic() - started,
                model_revision=MODEL_REVISION,
                compute_type=self.config.compute_type,
                segment_count=len(texts),
                mean_log_probability=sum(log_probabilities) / len(texts),
                mean_no_speech_probability=(
                    sum(no_speech_probabilities) / len(texts)
                ),
            )
        except SpeechError:
            raise
        except Exception:
            raise SpeechError("STT_INFERENCE_FAILED") from None
        finally:
            self._lock.release()
