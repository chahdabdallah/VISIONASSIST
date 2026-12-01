"""Opaque, session-scoped cursors for deterministic dashboard pagination."""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException


def utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timezone required.")
    return value.astimezone(timezone.utc)


def encode_cursor(kind, session_id, moment, item_id, *, filters=None) -> str:
    payload = {
        "v": 1,
        "kind": kind,
        "session": str(session_id),
        "time": utc(moment).isoformat(),
        "id": str(item_id),
        "filters": filters or {},
    }
    return base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")


def decode_cursor(value, kind, session_id, *, filters=None):
    if value is None:
        return None
    try:
        if not value or len(value) > 2048:
            raise ValueError
        raw = base64.b64decode(
            value + "=" * (-len(value) % 4),
            altchars=b"-_",
            validate=True,
        )
        payload = json.loads(raw)
        if (
            set(payload) != {"v", "kind", "session", "time", "id", "filters"}
            or payload["v"] != 1
            or payload["kind"] != kind
            or payload["session"] != str(session_id)
            or payload["filters"] != (filters or {})
        ):
            raise ValueError
        return utc(datetime.fromisoformat(payload["time"])), uuid.UUID(payload["id"])
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, binascii.Error):
        raise HTTPException(status_code=422, detail="Invalid pagination cursor.") from None
