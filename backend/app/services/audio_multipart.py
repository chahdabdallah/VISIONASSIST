"""Bounded multipart parsing; uploaded filenames are never used as paths."""

import asyncio
import uuid
from dataclasses import dataclass, field

from python_multipart import MultipartParser
from python_multipart.multipart import parse_options_header

from backend.app.services.audio_validation import AudioValidationError


def reject(message, status=422):
    raise AudioValidationError("INVALID_MULTIPART", message, status)


@dataclass(frozen=True)
class AudioSubmission:
    session_id: uuid.UUID
    client_request_id: uuid.UUID
    language: str
    media_type: str
    audio: bytes = field(repr=False)


def parse_audio_submission(body, content_type, *, max_audio_bytes=1048576):
    if len(body) > max_audio_bytes + 16384:
        reject("Upload exceeds the request size limit.", 413)

    try:
        media, options = parse_options_header(content_type)
    except Exception:
        reject("Invalid multipart content type.", 415)

    boundary = options.get(b"boundary", b"")
    if media != b"multipart/form-data":
        reject("Expected multipart/form-data.", 415)
    if not boundary or len(boundary) > 200:
        reject("Missing or invalid multipart boundary.")

    required = {"session_id", "client_request_id", "language", "audio"}
    parts = {}
    current = {}
    ended = False
    part_count = 0

    def part_begin():
        nonlocal current, part_count
        part_count += 1
        if part_count > 4:
            reject("Exactly four multipart fields are required.")
        current = {
            "headers": {},
            "header_name": bytearray(),
            "header_value": bytearray(),
            "header_bytes": 0,
            "data": bytearray(),
        }

    def header_piece(target, data, start, end):
        current["header_bytes"] += end - start
        if current["header_bytes"] > 4096:
            reject("Multipart headers exceed the limit.")
        current[target].extend(data[start:end])

    def header_end():
        name = bytes(current["header_name"]).lower()
        value = bytes(current["header_value"])
        if not name or name in current["headers"]:
            reject("Invalid or duplicate multipart header.")
        current["headers"][name] = value
        current["header_name"].clear()
        current["header_value"].clear()

    def headers_finished():
        headers = current["headers"]
        disposition, parameters = parse_options_header(
            headers.get(b"content-disposition", b"")
        )
        if disposition != b"form-data":
            reject("Invalid multipart disposition.")
        try:
            name = parameters.get(b"name", b"").decode("ascii")
        except UnicodeError:
            reject("Invalid multipart field name.")

        if name not in required or name in parts:
            reject("Unexpected or duplicate multipart field.")
        if name != "audio" and b"filename" in parameters:
            reject("Text fields must not be files.")
        if b"content-transfer-encoding" in headers:
            reject("Encoded multipart parts are unsupported.")

        current["name"] = name
        current["limit"] = max_audio_bytes if name == "audio" else 128

    def part_data(data, start, end):
        if "name" not in current:
            reject("Multipart headers are incomplete.")
        if len(current["data"]) + end - start > current["limit"]:
            reject("Multipart field exceeds its size limit.", 413)
        current["data"].extend(data[start:end])

    def part_end():
        name = current.get("name")
        if name is None:
            reject("Invalid multipart part.")
        parts[name] = (
            bytes(current["data"]),
            current["headers"].get(b"content-type", b""),
        )

    def finish():
        nonlocal ended
        ended = True

    callbacks = {
        "on_part_begin": part_begin,
        "on_header_field": lambda d, s, e: header_piece("header_name", d, s, e),
        "on_header_value": lambda d, s, e: header_piece("header_value", d, s, e),
        "on_header_end": header_end,
        "on_headers_finished": headers_finished,
        "on_part_data": part_data,
        "on_part_end": part_end,
        "on_end": finish,
    }

    try:
        parser = MultipartParser(boundary, callbacks)
        parser.write(body)
        parser.finalize()
    except AudioValidationError:
        raise
    except Exception:
        reject("Malformed multipart request.")

    if not ended or set(parts) != required:
        reject("Incomplete multipart request or missing fields.")

    try:
        session_id = uuid.UUID(parts["session_id"][0].decode("ascii"))
        request_id = uuid.UUID(parts["client_request_id"][0].decode("ascii"))
        language = parts["language"][0].decode("ascii")
        audio_type = parts["audio"][1].decode("ascii")
    except (ValueError, UnicodeError):
        reject("Invalid field encoding or UUID.")

    if language not in {"en", "fr", "auto"}:
        reject("Language must be auto, en, or fr.")

    return AudioSubmission(
        session_id=session_id,
        client_request_id=request_id,
        language=language,
        media_type=audio_type,
        audio=parts["audio"][0],
    )


async def read_audio_submission(
    request, *, max_audio_bytes=1048576, timeout_seconds=15,
):
    limit = max_audio_bytes + 16384
    chunks = []
    received = 0

    try:
        async with asyncio.timeout(timeout_seconds):
            async for chunk in request.stream():
                received += len(chunk)
                if received > limit:
                    reject("Upload exceeds the request size limit.", 413)
                chunks.append(chunk)
    except TimeoutError:
        raise AudioValidationError(
            "UPLOAD_TIMEOUT", "Audio upload timed out.", 408,
        ) from None

    return parse_audio_submission(
        b"".join(chunks),
        request.headers.get("content-type", ""),
        max_audio_bytes=max_audio_bytes,
    )
