import hashlib
import io
import math
import struct
import wave

import pytest

from backend.app.services.audio_validation import (
    AudioValidationError,
    validate_wav,
)


def make_wav(seconds=1, rate=16000, channels=1, width=2, silent=False):
    pcm = bytearray()
    for index in range(round(seconds * rate)):
        value = 0 if silent else int(
            10000 * math.sin(2 * math.pi * 440 * index / rate)
        )
        if width == 1:
            sample = bytes([128 + value // 256])
        else:
            sample = value.to_bytes(width, "little", signed=True)
        pcm.extend(sample * channels)

    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(channels)
        target.setsampwidth(width)
        target.setframerate(rate)
        target.writeframes(pcm)
    return output.getvalue()


def append_chunk(data, name, payload):
    chunk = name + struct.pack("<I", len(payload)) + payload
    if len(payload) % 2:
        chunk += b"\x00"
    body = data[8:] + chunk
    return b"RIFF" + struct.pack("<I", len(body)) + body


def assert_rejected(data, code, mime="audio/wav", **limits):
    with pytest.raises(AudioValidationError) as error:
        validate_wav(data, mime, **limits)
    assert error.value.code == code
    return error.value


def test_valid_pcm_metadata():
    data = make_wav()
    result = validate_wav(data, "audio/wav")
    assert result.duration_ms == 1000
    assert result.sample_rate == 16000
    assert result.byte_count == len(result.wav_bytes)
    assert result.sha256 == hashlib.sha256(result.wav_bytes).hexdigest()
    assert repr(result.wav_bytes) not in repr(result)

    with wave.open(io.BytesIO(result.wav_bytes), "rb") as audio:
        assert audio.getnchannels() == 1
        assert audio.getsampwidth() == 2
        assert audio.getframerate() == 16000
        assert audio.getcomptype() == "NONE"


@pytest.mark.parametrize("mime", [
    "audio/wav", "audio/x-wav", "audio/wave",
    "audio/vnd.wave", "audio/wav; codecs=1",
])
def test_supported_mime_types(mime):
    assert validate_wav(make_wav(), mime).duration_ms == 1000


@pytest.mark.parametrize("mime", [
    "audio/mpeg", "image/png", "application/octet-stream", "",
])
def test_unsupported_mime_rejected(mime):
    error = assert_rejected(make_wav(), "UNSUPPORTED_AUDIO", mime=mime)
    assert error.status_code == 415


def test_fake_wav_content_rejected():
    assert_rejected(b"This is not WAV audio", "INVALID_AUDIO")


def test_empty_upload_rejected():
    assert_rejected(b"", "EMPTY_AUDIO")


def test_empty_pcm_rejected():
    assert_rejected(make_wav(seconds=0), "EMPTY_AUDIO")


def test_silence_rejected():
    assert_rejected(make_wav(silent=True), "SILENT_AUDIO")


def test_size_limit_rejected():
    data = make_wav()
    error = assert_rejected(
        data, "AUDIO_TOO_LARGE", max_bytes=len(data) - 1,
    )
    assert error.status_code == 413


@pytest.mark.parametrize("seconds", [0.1, 31])
def test_duration_limits_rejected(seconds):
    assert_rejected(make_wav(seconds=seconds), "INVALID_AUDIO_DURATION")


@pytest.mark.parametrize("seconds", [0.25, 30])
def test_duration_boundaries_accepted(seconds):
    result = validate_wav(make_wav(seconds=seconds), "audio/wav")
    assert result.duration_ms == round(seconds * 1000)


@pytest.mark.parametrize("changes", [
    {"rate": 8000},
    {"rate": 48000},
    {"channels": 2},
    {"width": 1},
    {"width": 3},
])
def test_unapproved_pcm_formats_rejected(changes):
    assert_rejected(make_wav(**changes), "UNSUPPORTED_AUDIO")


def test_truncated_file_rejected():
    assert_rejected(make_wav()[:-10], "INVALID_AUDIO")


def test_incorrect_byte_rate_rejected():
    data = bytearray(make_wav())
    struct.pack_into("<I", data, 28, 123)
    assert_rejected(bytes(data), "INVALID_AUDIO")


def test_incorrect_block_alignment_rejected():
    data = bytearray(make_wav())
    struct.pack_into("<H", data, 32, 4)
    assert_rejected(bytes(data), "INVALID_AUDIO")


def test_duplicate_format_chunk_rejected():
    data = make_wav()
    assert_rejected(
        append_chunk(data, b"fmt ", data[20:36]), "INVALID_AUDIO",
    )


def test_duplicate_audio_chunk_rejected():
    data = make_wav()
    assert_rejected(
        append_chunk(data, b"data", data[44:]), "INVALID_AUDIO",
    )


def test_recorder_metadata_removed():
    clean = make_wav()
    marker = b"private-recorder-metadata"
    uploaded = append_chunk(clean, b"JUNK", marker)

    result = validate_wav(uploaded, "audio/wav")
    assert marker not in result.wav_bytes
    assert result.sha256 == validate_wav(clean, "audio/wav").sha256


def test_unsupported_encoding_rejected():
    data = bytearray(make_wav())
    struct.pack_into("<H", data, 20, 3)
    assert_rejected(bytes(data), "UNSUPPORTED_AUDIO")
