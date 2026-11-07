"""Authorized bridge from question orchestration to Member 2 retrieval.

The adapter never exposes ``image_path``.  It converts only completed,
session-scoped frames into private in-process image bytes for the evidence
selector; public API responses still use the protected frame endpoints.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.app.ai.retrieval_contract import (
    RetrievalRequest,
    RetrievalUnavailable,
    VisualEvidence,
)


class M2RetrievalAdapter:
    """Retrieve only stored evidence belonging to the requesting session."""

    def __init__(self, *, service=None, image_storage_directory=None, clock=None):
        if service is None:
            from vision.retrieval.retrieval_service import MultimediaRetrievalService

            service = MultimediaRetrievalService()
        self.service = service
        self.root = Path(
            image_storage_directory
            or os.environ.get(
                "VISION_IMAGE_STORAGE_DIR",
                Path(os.environ.get("LOCALAPPDATA", Path.home()))
                / "VISIONASSIST" / "frames",
            )
        ).expanduser().resolve()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    async def retrieve(self, request: RetrievalRequest) -> tuple[VisualEvidence, ...]:
        try:
            return await asyncio.to_thread(self._retrieve, request)
        except RetrievalUnavailable:
            raise
        except Exception as error:
            raise RetrievalUnavailable("M2 retrieval is unavailable.") from error

    def _retrieve(self, request: RetrievalRequest) -> tuple[VisualEvidence, ...]:
        from sqlalchemy import select

        from vision.retrieval.retrieval_service import TimeWindow

        window = TimeWindow(request.start, request.end)
        if request.kind.value == "current_view":
            candidates = self.service.search_by_time(
                request.session_id,
                request.start,
                request.end,
                limit=request.top_k,
            )
        else:
            candidates = self.service.search_hybrid(
                request.session_id,
                request.transcript,
                time_window=window,
                limit=request.top_k,
            )

        if not candidates:
            return ()

        Frame, *_ = self.service._orm()
        with self.service.session_factory() as db:
            rows = db.scalars(
                select(Frame).where(
                    Frame.session_id == request.session_id,
                    Frame.frame_id.in_([item.frame_id for item in candidates]),
                    Frame.processing_status == "completed",
                )
            )
            frames = {row.frame_id: row for row in rows}

        now = self.clock()
        evidence = []
        for candidate in candidates:
            frame = frames.get(candidate.frame_id)
            if frame is None or frame.processed_at is None:
                continue
            path = self.root / f"{candidate.frame_id}.jpg"
            try:
                image_bytes = path.read_bytes()
            except OSError:
                continue
            if not image_bytes:
                continue
            # Member 2 ranking scores are retrieval-fusion weights, not a
            # calibrated confidence.  Direct OCR/object signals are stronger
            # than semantic-only fallback, while stable order remains M2's.
            score = 0.8 if set(candidate.match_signals) & {"ocr", "object"} else 0.6
            evidence.append(VisualEvidence(
                frame_id=candidate.frame_id,
                session_id=candidate.session_id,
                captured_at=candidate.captured_at,
                processed_at=frame.processed_at,
                expires_at=now + timedelta(hours=24),
                score=score,
                image_bytes=image_bytes,
                image_mime_type="image/jpeg",
                ocr=tuple(candidate.ocr_regions),
                objects=tuple(candidate.objects),
            ))
        return tuple(evidence)
