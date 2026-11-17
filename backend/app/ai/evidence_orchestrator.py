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
        freshness_seconds=120, timeout_seconds=180, clock=None,
    ):
        if not math.isfinite(minimum_score) or not 0 <= minimum_score <= 1:
            raise ValueError("Invalid relevance threshold.")
        if not 1 <= top_k <= 10:
            raise ValueError("Invalid evidence count.")
        if not 0 < freshness_seconds <= 120:
            raise ValueError("Invalid current-evidence freshness.")
        if not 0 < timeout_seconds <= 600:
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
            # Freshness is measured from when the question was asked, the
            # same moment the retrieval adapter searches around. Measuring it
            # from now would reject the question's own frame whenever speech
            # recognition takes longer than the freshness interval. The
            # anchor is never after now, so this only ever widens the window.
            start = intent.anchor - timedelta(seconds=self.freshness_seconds)
            # Frames can arrive while the user is finishing the spoken
            # question. For a current-view request, use the newest saved frame
            # available now, while retaining the short freshness bound.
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

        loop = asyncio.get_running_loop()
        # If no saved image exists, wait briefly for the next camera frame;
        # do not leave a voice question appearing to process for minutes.
        deadline = loop.time() + self.timeout_seconds
        # Give the vision worker a bounded window to analyse a frame showing
        # the scene at question time. The adapter itself falls back to the
        # newest analysed frame after its grace period (40 s after the
        # question), so this outer bound must be longer than that grace.
        current_frame_deadline = loop.time() + min(self.timeout_seconds, 75.0)
        candidates = ()
        retrieval_error = None
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                return EvidenceSelection(
                    "unavailable",
                    reason=retrieval_error or "NO_VALID_EVIDENCE",
                )
            try:
                candidates = await asyncio.wait_for(
                    self.adapter.retrieve(request), timeout=remaining,
                )
                retrieval_error = None
            except asyncio.TimeoutError:
                return EvidenceSelection("unavailable", reason="RETRIEVAL_TIMEOUT")
            except RetrievalUnavailable:
                retrieval_error = "RETRIEVAL_UNAVAILABLE"
            except Exception:
                retrieval_error = "RETRIEVAL_FAILED"
            if candidates:
                break
            if intent.kind != IntentKind.CURRENT:
                # Memory questions wait only while the vision worker is still
                # analysing frames from the asked period (walking fast).
                waiter = getattr(self.adapter, "should_wait", None)
                if (
                    retrieval_error is not None or waiter is None
                    or not await waiter(request)
                ):
                    return EvidenceSelection(
                        "unavailable",
                        reason=retrieval_error or "NO_VALID_EVIDENCE",
                    )
            if loop.time() >= current_frame_deadline:
                return EvidenceSelection(
                    "unavailable",
                    reason=retrieval_error or "NO_VALID_EVIDENCE",
                )
            remaining = deadline - loop.time()
            if remaining <= 0:
                return EvidenceSelection(
                    "unavailable",
                    reason=retrieval_error or "NO_VALID_EVIDENCE",
                )
            # Selected frames may still be waiting for OCR/object processing.
            await asyncio.sleep(min(1.0, remaining))

        if not isinstance(candidates, (tuple, list)) or len(candidates) > self.top_k:
            return EvidenceSelection("unavailable", reason="INVALID_RETRIEVAL_RESULT")

        now = self.clock()
        if not aware(now):
            raise ValueError("Invalid evidence clock.")
        if intent.kind == IntentKind.CURRENT:
            # While waiting, the worker may have analysed a frame captured
            # after the wait began: that frame is the current view.
            end = max(end, now)
        accepted = {}
        for item in candidates:
            if (
                not isinstance(item, VisualEvidence)
                or not isinstance(item.frame_id, UUID)
                or not isinstance(item.session_id, UUID)
                or item.session_id != session_id
                or not aware(item.captured_at)
                or not aware(item.expires_at)
                or (
                    item.processed_at is not None
                    and not aware(item.processed_at)
                )
                or item.processing_status not in {
                    "pending", "processing", "completed", "failed",
                }
                or (
                    item.processing_status == "completed"
                    and item.processed_at is None
                )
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
                or (
                    item.processed_at is not None
                    and item.processed_at < item.captured_at
                )
                or (item.processed_at is not None and item.processed_at > now)
                or item.captured_at > now
                or not isinstance(item.image_bytes, bytes)
                or not item.image_bytes
                or len(item.image_bytes) > 10 * 1024 * 1024
                or item.image_mime_type not in {"image/jpeg", "image/png"}
                or item.score < self.minimum_score
            ):
                continue
            if item.captured_at > end:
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
