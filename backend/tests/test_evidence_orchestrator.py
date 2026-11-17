"""Controlled M2 adapter tests; not proof of real retrieval integration."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

import pytest

from backend.app.ai.evidence_orchestrator import EvidenceOrchestrator
from backend.app.ai.question_intent import interpret_question
from backend.app.ai.retrieval_contract import (
    UnavailableM2Adapter, VisualEvidence,
)


NOW = datetime(2026, 11, 3, 12, tzinfo=timezone.utc)
SESSION = uuid.uuid4()


def image_bytes():
    import io
    from PIL import Image

    output = io.BytesIO()
    Image.new("RGB", (8, 8), color="blue").save(output, format="JPEG")
    return output.getvalue()


def evidence(**changes):
    values = dict(
        frame_id=uuid.uuid4(),
        session_id=SESSION,
        captured_at=NOW - timedelta(seconds=1),
        processed_at=NOW,
        expires_at=NOW + timedelta(minutes=5),
        score=0.9,
        image_bytes=image_bytes(),
        image_mime_type="image/jpeg",
    )
    values.update(changes)
    return VisualEvidence(**values)


class Adapter:
    def __init__(self, items):
        self.items = items
        self.requests = []

    async def retrieve(self, request):
        self.requests.append(request)
        return self.items


def select(items, question="What is in front of me?", **options):
    adapter = Adapter(items)
    orchestrator = EvidenceOrchestrator(
        adapter, minimum_score=0.5, clock=lambda: NOW, **options,
    )
    intent = interpret_question(question, "en", NOW)
    result = asyncio.run(orchestrator.select(SESSION, intent))
    return result, adapter


def test_fresh_current_frame_selected():
    item = evidence()
    result, adapter = select([item])
    assert result.status == "selected"
    assert result.evidence == (item,)
    request = adapter.requests[0]
    assert request.session_id == SESSION
    assert request.start == NOW - timedelta(seconds=120)
    assert request.top_k == 5
    assert request.minimum_score == 0.5


@pytest.mark.parametrize("age", [120.001, 180])
def test_stale_current_frame_rejected(age):
    result, adapter = select([
        evidence(captured_at=NOW - timedelta(seconds=age)),
    ])
    assert result.status == "unavailable"
    assert result.evidence == ()


def test_exact_freshness_boundary_accepted():
    result, adapter = select([
        evidence(captured_at=NOW - timedelta(seconds=120)),
    ])
    assert result.status == "selected"


def test_current_question_accepts_saved_frame_still_being_processed():
    item = evidence(
        captured_at=NOW - timedelta(seconds=20),
        processed_at=None,
        processing_status="processing",
    )
    result, _ = select([item])
    assert result.status == "selected"
    assert result.evidence == (item,)


def test_historical_sign_not_replaced_with_current_request():
    old = evidence(captured_at=NOW - timedelta(minutes=5))
    result, adapter = select(
        [old], question="What did the sign I just passed say?",
    )
    assert result.status == "selected"
    assert adapter.requests[0].kind.value == "recently_passed"
    assert adapter.requests[0].start == NOW - timedelta(minutes=15)
    assert adapter.requests[0].end == NOW


def test_explicit_time_window_excludes_older_frame():
    result, adapter = select(
        [evidence(captured_at=NOW - timedelta(minutes=10))],
        question="What signs appeared in the last 5 minutes?",
    )
    assert result.status == "unavailable"


def test_wrong_session_fails_closed():
    result, adapter = select([
        evidence(session_id=uuid.uuid4()),
    ])
    assert result.status == "unavailable"
    assert result.reason == "INVALID_RETRIEVAL_RESULT"


@pytest.mark.parametrize("changes", [
    {"deleted": True},
    {"expires_at": NOW},
    {"image_bytes": b""},
    {"image_mime_type": "text/html"},
    {"score": 0.1},
    {"captured_at": NOW + timedelta(seconds=1)},
    {"processed_at": NOW + timedelta(seconds=1)},
], ids=[
    "deleted", "expired", "missing-image", "wrong-mime",
    "low-score", "future-frame", "future-processing",
])
def test_unavailable_evidence_is_excluded(changes):
    result, adapter = select([evidence(**changes)])
    assert result.status == "unavailable"
    assert result.evidence == ()


def test_no_frames_is_missing_evidence_not_absence():
    result, adapter = select([])
    assert result.status == "unavailable"
    assert result.reason == "NO_VALID_EVIDENCE"


def test_ambiguous_question_does_not_call_m2():
    # "What is that?" now means the current view; a mixed now/earlier
    # question remains genuinely ambiguous.
    result, adapter = select([], question="What is in front of me now compared with earlier?")
    assert result.status == "clarification_required"
    assert adapter.requests == []


def test_ties_have_stable_order():
    first = evidence(frame_id=uuid.UUID(int=1))
    second = evidence(frame_id=uuid.UUID(int=2))
    a, _ = select([second, first])
    b, _ = select([first, second])
    assert a.evidence == b.evidence == (first, second)


def test_conflicting_duplicate_frame_rejected():
    item = evidence()
    result, adapter = select([item, replace(item, score=0.8)])
    assert result.reason == "CONFLICTING_EVIDENCE"


def test_unimplemented_m2_is_honestly_unavailable():
    orchestrator = EvidenceOrchestrator(
        UnavailableM2Adapter(), minimum_score=0.5, clock=lambda: NOW,
    )
    result = asyncio.run(orchestrator.select(
        SESSION, interpret_question("What is in front of me?", "en", NOW),
    ))
    assert result.reason == "RETRIEVAL_UNAVAILABLE"


def test_retrieval_timeout():
    class SlowAdapter:
        async def retrieve(self, request):
            await asyncio.sleep(1)
            return ()

    orchestrator = EvidenceOrchestrator(
        SlowAdapter(), minimum_score=0.5,
        timeout_seconds=0.01, clock=lambda: NOW,
    )
    result = asyncio.run(orchestrator.select(
        SESSION, interpret_question("What is in front of me?", "en", NOW),
    ))
    assert result.reason == "RETRIEVAL_TIMEOUT"


def test_naive_timestamp_rejected():
    result, adapter = select([
        evidence(captured_at=datetime(2026, 11, 3, 12)),
    ])
    assert result.reason == "INVALID_RETRIEVAL_RESULT"


def test_nonfinite_score_rejected():
    result, adapter = select([evidence(score=float("nan"))])
    assert result.reason == "INVALID_RETRIEVAL_RESULT"


def test_question_frame_accepted_when_speech_recognition_was_slow():
    """The freshness window is measured from when the question was asked."""
    asked = NOW - timedelta(seconds=10)          # recognised 10 s later
    item = evidence(captured_at=asked - timedelta(seconds=1), processed_at=NOW)
    adapter = Adapter([item])
    orchestrator = EvidenceOrchestrator(
        adapter, minimum_score=0.5, clock=lambda: NOW, freshness_seconds=3,
    )
    intent = interpret_question("What is in front of me?", "en", asked)
    result = asyncio.run(orchestrator.select(SESSION, intent))
    assert result.status == "selected" and result.evidence == (item,)
    assert adapter.requests[0].start == asked - timedelta(seconds=3)
    # A frame older than the interval before the question is still rejected.
    old = evidence(captured_at=asked - timedelta(seconds=4), processed_at=NOW)
    orchestrator = EvidenceOrchestrator(
        Adapter([old]), minimum_score=0.5, clock=lambda: NOW, freshness_seconds=3,
        timeout_seconds=1,
    )
    assert asyncio.run(orchestrator.select(SESSION, intent)).status == "unavailable"
