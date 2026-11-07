"""Evidence orchestration only; visual search remains Member 2's responsibility."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from uuid import UUID

from backend.app.ai.question_intent import IntentKind, QuestionIntent
from backend.app.ai.evidence_images import valid_image
from backend.app.ai.retrieval_contract import (
    RetrievalRequest, RetrievalUnavailable, VisualEvidence,
)


@dataclass(frozen=True)
class EvidenceSelection:
    status: str
    evidence: tuple[VisualEvidence, ...] = ()
    reason: str | None = None


def aware(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


class EvidenceOrchestrator:
    def __init__(
        self, adapter, *, minimum_score, top_k=5,
        freshness_seconds=3, timeout_seconds=2, clock=None,
    ):
        if not math.isfinite(minimum_score) or not 0 <= minimum_score <= 1:
            raise ValueError("Invalid relevance threshold.")
        if not 1 <= top_k <= 10:
            raise ValueError("Invalid evidence count.")
        if not 0 < freshness_seconds <= 3:
            raise ValueError("Invalid current-evidence freshness.")
        if not 0 < timeout_seconds <= 2:
            raise ValueError("Invalid retrieval timeout.")
        self.adapter = adapter
        self.minimum_score = minimum_score
        self.top_k = top_k
        self.freshness_seconds = freshness_seconds
        self.timeout_seconds = timeout_seconds
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    async def select(self, session_id, intent: QuestionIntent):
        if not isinstance(session_id, UUID):
            raise ValueError("Session UUID required.")
        if intent.kind == IntentKind.CLARIFY:
            return EvidenceSelection(
                "clarification_required", reason="AMBIGUOUS_QUESTION",
            )

        now = self.clock()
        if not aware(now) or not aware(intent.anchor) or intent.anchor > now:
            raise ValueError("Invalid evidence time anchor.")

        start, end = intent.start, intent.end
        if intent.kind == IntentKind.CURRENT:
            start = now - timedelta(seconds=self.freshness_seconds)
            end = now
        request = RetrievalRequest(
            session_id=session_id,
            kind=intent.kind,
            transcript=intent.transcript,
            language=intent.language,
            anchor=intent.anchor,
            start=start,
            end=end,
            top_k=self.top_k,
            minimum_score=self.minimum_score,
        )

        try:
            candidates = await asyncio.wait_for(
                self.adapter.retrieve(request),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            return EvidenceSelection("unavailable", reason="RETRIEVAL_TIMEOUT")
        except RetrievalUnavailable:
            return EvidenceSelection("unavailable", reason="RETRIEVAL_UNAVAILABLE")
        except Exception:
            return EvidenceSelection("unavailable", reason="RETRIEVAL_FAILED")

        if not isinstance(candidates, (tuple, list)) or len(candidates) > self.top_k:
            return EvidenceSelection("unavailable", reason="INVALID_RETRIEVAL_RESULT")

        now = self.clock()
        if not aware(now):
            raise ValueError("Invalid evidence clock.")
        accepted = {}
        for item in candidates:
            if (
                not isinstance(item, VisualEvidence)
                or not isinstance(item.frame_id, UUID)
                or not isinstance(item.session_id, UUID)
                or item.session_id != session_id
                or not all(aware(value) for value in (
                    item.captured_at, item.processed_at, item.expires_at,
                ))
                or not isinstance(item.score, (float, int))
                or not math.isfinite(item.score)
                or not 0 <= item.score <= 1
            ):
                return EvidenceSelection(
                    "unavailable", reason="INVALID_RETRIEVAL_RESULT",
                )

            if (
                item.deleted
                or item.expires_at <= now
                or item.processed_at < item.captured_at
                or item.processed_at > now
                or item.captured_at > now
                or not isinstance(item.image_bytes, bytes)
                or not item.image_bytes
                or len(item.image_bytes) > 10 * 1024 * 1024
                or item.image_mime_type not in {"image/jpeg", "image/png"}
                or item.score < self.minimum_score
            ):
                continue
            if intent.kind == IntentKind.CURRENT:
                if (now - item.captured_at).total_seconds() > self.freshness_seconds:
                    continue
            else:
                if item.captured_at > intent.anchor:
                    continue
                if start is not None and item.captured_at < start:
                    continue
                if end is not None and item.captured_at > end:
                    continue

            if not valid_image(item.image_bytes, item.image_mime_type):
                continue

            previous = accepted.get(item.frame_id)
            if previous is not None and previous != item:
                return EvidenceSelection(
                    "unavailable", reason="CONFLICTING_EVIDENCE",
                )
            accepted[item.frame_id] = item

        # Stable order; similarity is ranking metadata, not certainty.
        ordered = tuple(sorted(
            accepted.values(),
            key=lambda item: (
                -item.score,
                -item.captured_at.timestamp(),
                str(item.frame_id),
            ),
        ))
        if not ordered:
            return EvidenceSelection("unavailable", reason="NO_VALID_EVIDENCE")
        return EvidenceSelection("selected", evidence=ordered)
