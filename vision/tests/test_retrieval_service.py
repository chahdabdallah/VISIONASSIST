from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from vision.retrieval.retrieval_service import (
    MultimediaRetrievalService,
    RetrievalEvidence,
    RetrievalValidationError,
    TimeWindow,
    decode_cursor,
    encode_cursor,
)


def evidence(frame_id, captured_at, signal, score=1.0):
    return RetrievalEvidence(
        frame_id, SESSION_ID, captured_at, (), (), f"frame:{frame_id}", score,
        (signal,), "completed", signal == "semantic",
    )


SESSION_ID = uuid4()
NOW = datetime.now(timezone.utc)


def test_cursor_is_scoped_to_session_and_time_filter():
    window = TimeWindow(NOW - timedelta(minutes=1), NOW)
    frame_id = uuid4()
    token = encode_cursor(SESSION_ID, NOW, frame_id, window)
    assert decode_cursor(token, SESSION_ID, window) == (NOW, frame_id)
    with pytest.raises(RetrievalValidationError):
        decode_cursor(token, uuid4(), window)
    with pytest.raises(RetrievalValidationError):
        decode_cursor(token, SESSION_ID, TimeWindow())


def test_invalid_inputs_are_rejected_before_database_access():
    service = MultimediaRetrievalService(session_factory=lambda: None)
    with pytest.raises(RetrievalValidationError):
        service.list_frames("not-a-uuid")
    with pytest.raises(RetrievalValidationError):
        service.list_frames(SESSION_ID, limit=0)
    with pytest.raises(RetrievalValidationError):
        service.search_by_keyword(SESSION_ID, " ")
    with pytest.raises(RetrievalValidationError):
        TimeWindow(NOW, NOW - timedelta(seconds=1))


def test_hybrid_uses_rrf_merges_signals_and_marks_semantic_only_weak():
    first, second, third = uuid4(), uuid4(), uuid4()

    class Service(MultimediaRetrievalService):
        def search_by_keyword(self, *args):
            return (evidence(first, NOW, "ocr"), evidence(second, NOW - timedelta(seconds=1), "ocr"))
        def search_by_objects(self, *args):
            return (evidence(first, NOW, "object"),)
        def search_semantic(self, *args):
            return (evidence(third, NOW - timedelta(seconds=2), "semantic"),)

    results = Service(session_factory=lambda: None).search_hybrid(SESSION_ID, "book", limit=3)

    assert [item.frame_id for item in results] == [first, third, second]
    assert results[0].match_signals == ("object", "ocr")
    assert results[0].weak_evidence is False
    assert results[1].match_signals == ("semantic",)
    assert results[1].weak_evidence is True


def test_evidence_references_are_internal_not_storage_paths():
    item = evidence(uuid4(), NOW, "ocr")
    assert item.image_ref.startswith("frame:")
    assert "/" not in item.image_ref and "\\" not in item.image_ref
