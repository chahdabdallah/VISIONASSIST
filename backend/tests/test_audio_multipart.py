import asyncio
import uuid

import pytest

from backend.app.services.audio_multipart import (
    parse_audio_submission,
    read_audio_submission,
)
from backend.app.services.audio_validation import AudioValidationError


BOUNDARY = b"visionassist-test-boundary"
CONTENT_TYPE = "multipart/form-data; boundary=" + BOUNDARY.decode()
SESSION_ID = uuid.uuid4()
REQUEST_ID = uuid.uuid4()


def fields():
    return [
        ("session_id", str(SESSION_ID).encode(), None),
        ("client_request_id", str(REQUEST_ID).encode(), None),
        ("language", b"en", None),
        ("audio", b"synthetic-audio", b"audio/wav"),
    ]


def multipart(items):
    output = bytearray()
    for name, data, media in items:
        output.extend(b"--" + BOUNDARY + b"\r\n")
        disposition = f'Content-Disposition: form-data; name="{name}"'
        if media is not None:
            disposition += '; filename="../../private.wav"'
        output.extend(disposition.encode() + b"\r\n")
        if media is not None:
            output.extend(b"Content-Type: " + media + b"\r\n")
        output.extend(b"\r\n" + data + b"\r\n")
    output.extend(b"--" + BOUNDARY + b"--\r\n")
    return bytes(output)


def test_valid_submission():
    result = parse_audio_submission(multipart(fields()), CONTENT_TYPE)
    assert result.session_id == SESSION_ID
    assert result.client_request_id == REQUEST_ID
    assert result.language == "en"
    assert result.media_type == "audio/wav"
    assert result.audio == b"synthetic-audio"
    assert "synthetic-audio" not in repr(result)
    assert "private.wav" not in repr(result)


def test_french_submission():
    items = fields()
    items[2] = ("language", b"fr", None)
    assert parse_audio_submission(
        multipart(items), CONTENT_TYPE,
    ).language == "fr"


def test_auto_language_submission():
    items = fields()
    items[2] = ("language", b"auto", None)
    assert parse_audio_submission(
        multipart(items), CONTENT_TYPE,
    ).language == "auto"


@pytest.mark.parametrize("index", range(4))
def test_missing_field(index):
    items = fields()
    items.pop(index)
    with pytest.raises(AudioValidationError):
        parse_audio_submission(multipart(items), CONTENT_TYPE)


def test_duplicate_field():
    items = fields()
    items[2] = items[0]
    with pytest.raises(AudioValidationError):
        parse_audio_submission(multipart(items), CONTENT_TYPE)


def test_unexpected_field():
    items = fields()
    items[2] = ("unexpected", b"value", None)
    with pytest.raises(AudioValidationError):
        parse_audio_submission(multipart(items), CONTENT_TYPE)


def test_extra_part():
    with pytest.raises(AudioValidationError):
        parse_audio_submission(
            multipart(fields() + [("extra", b"x", None)]),
            CONTENT_TYPE,
        )


@pytest.mark.parametrize("index", [0, 1])
def test_invalid_uuid(index):
    items = fields()
    items[index] = (items[index][0], b"invalid", None)
    with pytest.raises(AudioValidationError):
        parse_audio_submission(multipart(items), CONTENT_TYPE)


@pytest.mark.parametrize("language", [b"de", b"EN", b"", b"\xff"])
def test_invalid_language(language):
    items = fields()
    items[2] = ("language", language, None)
    with pytest.raises(AudioValidationError):
        parse_audio_submission(multipart(items), CONTENT_TYPE)


def test_text_field_cannot_be_file():
    items = fields()
    items[2] = ("language", b"en", b"text/plain")
    with pytest.raises(AudioValidationError):
        parse_audio_submission(multipart(items), CONTENT_TYPE)


def test_oversized_text_field():
    items = fields()
    items[2] = ("language", b"a" * 129, None)
    with pytest.raises(AudioValidationError) as error:
        parse_audio_submission(multipart(items), CONTENT_TYPE)
    assert error.value.status_code == 413


def test_oversized_audio():
    with pytest.raises(AudioValidationError) as error:
        parse_audio_submission(
            multipart(fields()), CONTENT_TYPE, max_audio_bytes=4,
        )
    assert error.value.status_code == 413


def test_oversized_body():
    with pytest.raises(AudioValidationError) as error:
        parse_audio_submission(b"x" * 17000, CONTENT_TYPE, max_audio_bytes=4)
    assert error.value.status_code == 413


@pytest.mark.parametrize(
    "content_type",
    ["application/json", "multipart/form-data", "multipart/form-data; boundary="],
)
def test_invalid_content_type(content_type):
    with pytest.raises(AudioValidationError):
        parse_audio_submission(multipart(fields()), content_type)


def test_truncated_request():
    body = multipart(fields())
    body = body[:body.rfind(b"--" + BOUNDARY)]
    with pytest.raises(AudioValidationError):
        parse_audio_submission(body, CONTENT_TYPE)


def test_duplicate_header():
    body = multipart(fields()).replace(
        b'name="language"\r\n',
        b'name="language"\r\nContent-Disposition: form-data; name="language"\r\n',
        1,
    )
    with pytest.raises(AudioValidationError):
        parse_audio_submission(body, CONTENT_TYPE)


def test_oversized_header():
    body = multipart(fields()).replace(
        b'name="language"\r\n',
        b'name="language"\r\nX-Test: ' + b"x" * 4097 + b"\r\n",
        1,
    )
    with pytest.raises(AudioValidationError):
        parse_audio_submission(body, CONTENT_TYPE)


def test_transfer_encoding_rejected():
    body = multipart(fields()).replace(
        b"Content-Type: audio/wav\r\n",
        b"Content-Type: audio/wav\r\nContent-Transfer-Encoding: base64\r\n",
        1,
    )
    with pytest.raises(AudioValidationError):
        parse_audio_submission(body, CONTENT_TYPE)


class FakeRequest:
    headers = {"content-type": CONTENT_TYPE}

    def __init__(self, body, delay=0):
        self.body = body
        self.delay = delay

    async def stream(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        for offset in range(0, len(self.body), 7):
            yield self.body[offset:offset + 7]


def test_chunked_request():
    result = asyncio.run(
        read_audio_submission(FakeRequest(multipart(fields())))
    )
    assert result.session_id == SESSION_ID
    assert result.audio == b"synthetic-audio"


def test_stream_size_limit():
    with pytest.raises(AudioValidationError) as error:
        asyncio.run(read_audio_submission(
            FakeRequest(b"x" * 17000), max_audio_bytes=4,
        ))
    assert error.value.status_code == 413


def test_upload_timeout():
    with pytest.raises(AudioValidationError) as error:
        asyncio.run(read_audio_submission(
            FakeRequest(multipart(fields()), delay=0.1),
            timeout_seconds=0.01,
        ))
    assert error.value.code == "UPLOAD_TIMEOUT"
    assert error.value.status_code == 408
