"""Bounded PCM WAV validation and metadata-free normalization."""

from array import array
from dataclasses import dataclass, field
import hashlib
import io
import math
import struct
import sys
import wave


class AudioValidationError(ValueError):
    def __init__(self, code, message, status_code=422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ValidatedWav:
    byte_count: int
    duration_ms: int
    sample_rate: int
    sha256: str
    wav_bytes: bytes = field(repr=False)


def reject(code, message, status_code=422):
    raise AudioValidationError(code, message, status_code)


def validate_wav(
    data: bytes,
    media_type: str,
    *,
    max_bytes=1024 * 1024,
    max_duration_seconds=30,
    min_duration_seconds=0.25,
    silence_rms=0.0001,
) -> ValidatedWav:
    if not isinstance(data, bytes) or not data:
        reject("EMPTY_AUDIO", "An audio recording is required.")

    if len(data) > max_bytes:
        reject("AUDIO_TOO_LARGE", "Audio exceeds the upload limit.", 413)

    mime = (media_type or "").partition(";")[0].strip().lower()
    if mime not in {
        "audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave",
    }:
        reject("UNSUPPORTED_AUDIO", "A WAV media type is required.", 415)

    if (
        len(data) < 12
        or data[:4] != b"RIFF"
        or data[8:12] != b"WAVE"
        or struct.unpack_from("<I", data, 4)[0] + 8 != len(data)
    ):
        reject("INVALID_AUDIO", "Malformed or incomplete WAV recording.")

    position = 12
    chunks = {}
    chunk_count = 0

    while position < len(data):
        chunk_count += 1
        if chunk_count > 128 or position + 8 > len(data):
            reject("INVALID_AUDIO", "Invalid WAV chunk structure.")

        name = data[position:position + 4]
        size = struct.unpack_from("<I", data, position + 4)[0]
        start = position + 8
        end = start + size
        position = end + (size & 1)

        if end > len(data) or position > len(data):
            reject("INVALID_AUDIO", "Truncated WAV chunk.")

        if name in {b"fmt ", b"data"}:
            if name in chunks:
                reject("INVALID_AUDIO", "Duplicate WAV format or audio chunk.")
            chunks[name] = (start, size)

    if b"fmt " not in chunks or b"data" not in chunks:
        reject("INVALID_AUDIO", "WAV format and audio chunks are required.")

    fmt_start, fmt_size = chunks[b"fmt "]
    if fmt_size < 16:
        reject("INVALID_AUDIO", "Invalid WAV format header.")

    encoding, channels, rate, byte_rate, alignment, bits = struct.unpack_from(
        "<HHIIHH", data, fmt_start,
    )

    if (encoding, channels, rate, bits) != (1, 1, 16000, 16):
        reject(
            "UNSUPPORTED_AUDIO",
            "Use 16 kHz mono 16-bit PCM WAV.",
            415,
        )

    if alignment != 2 or byte_rate != 32000:
        reject("INVALID_AUDIO", "Inconsistent WAV format metadata.")

    _, pcm_size = chunks[b"data"]
    if pcm_size == 0:
        reject("EMPTY_AUDIO", "The recording contains no audio samples.")
    if pcm_size % alignment:
        reject("INVALID_AUDIO", "Incomplete PCM audio frame.")

    frame_count = pcm_size // alignment
    duration = frame_count / rate
    if not min_duration_seconds <= duration <= max_duration_seconds:
        reject("INVALID_AUDIO_DURATION", "Recording duration is outside the limits.")

    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            if source.getnframes() != frame_count:
                reject("INVALID_AUDIO", "Inconsistent audio frame count.")
            pcm = source.readframes(frame_count)
    except (wave.Error, EOFError, struct.error):
        reject("INVALID_AUDIO", "The WAV recording could not be decoded.")

    if len(pcm) != pcm_size:
        reject("INVALID_AUDIO", "Decoded audio is incomplete.")

    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()

    rms = math.sqrt(sum(value * value for value in samples) / len(samples)) / 32768
    if rms <= silence_rms:
        reject("SILENT_AUDIO", "The recording is silent or too quiet.")

    # Strip ancillary chunks rather than retaining recorder metadata.
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(pcm)

    normalized = output.getvalue()
    return ValidatedWav(
        byte_count=len(normalized),
        duration_ms=round(duration * 1000),
        sample_rate=16000,
        sha256=hashlib.sha256(normalized).hexdigest(),
        wav_bytes=normalized,
    )
