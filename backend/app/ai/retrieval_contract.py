"""Proposed internal M2 handoff; not a new public API."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID

from backend.app.ai.question_intent import IntentKind


class RetrievalUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class RetrievalRequest:
    session_id: UUID
    kind: IntentKind
    transcript: str = field(repr=False)
    language: str
    anchor: datetime
    start: datetime | None
    end: datetime | None
    top_k: int
    minimum_score: float


@dataclass(frozen=True)
class VisualEvidence:
    frame_id: UUID
    session_id: UUID
    captured_at: datetime
    processed_at: datetime | None
    expires_at: datetime
    score: float
    image_bytes: bytes = field(repr=False)
    image_mime_type: str
    ocr: tuple = field(default=(), repr=False)
    objects: tuple = field(default=(), repr=False)
    deleted: bool = False
    processing_status: str = "completed"


class RetrievalPort(Protocol):
    async def retrieve(
        self, request: RetrievalRequest,
    ) -> tuple[VisualEvidence, ...]:
        """Return session-scoped saved images and any analysis already available."""
        ...


class UnavailableM2Adapter:
    async def retrieve(self, request):
        raise RetrievalUnavailable("M2 retrieval integration is unavailable.")
