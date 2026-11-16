import io
import wave

import pytest

from backend.app.ai.bounded_audio import BoundedAudioBuffer


def test_accepts_audio_under_limit():
    buf = BoundedAudioBuffer(max_bytes=100)
    buf.write(b"a" * 50)
    assert buf.getvalue() == b"a" * 50


def test_rejects_oversized_write():
    buf = BoundedAudioBuffer(max_bytes=100)
    buf.write(b"a" * 90)

    with pytest.raises(RuntimeError, match="ANSWER_AUDIO_INVALID"):
        buf.write(b"b" * 20)

    assert len(buf.getvalue()) == 90


def test_allows_wav_header_rewrite():
    buf = BoundedAudioBuffer(max_bytes=4096)

    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00" * 320)

    buf.seek(0)
    with wave.open(io.BytesIO(buf.getvalue()), "rb") as wav:
        assert wav.getnframes() == 160


def test_rejects_wav_exceeding_buffer_limit():
    buf = BoundedAudioBuffer(max_bytes=100)

    with pytest.raises(RuntimeError, match="ANSWER_AUDIO_INVALID"):
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00" * 200)
