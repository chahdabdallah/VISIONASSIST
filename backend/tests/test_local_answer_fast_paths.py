"""Regression coverage for the successful OCR and pending-frame answer paths."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline
from backend.app.ai.retrieval_contract import VisualEvidence


NOW = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)


def evidence(status="completed"):
    return VisualEvidence(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=NOW - timedelta(seconds=2),
        processed_at=NOW if status == "completed" else None,
        expires_at=NOW + timedelta(hours=1),
        score=0.9,
        image_bytes=b"stored-jpeg",
        image_mime_type="image/jpeg",
        ocr=({
            "text": "It was the best of times",
            "confidence": 0.96,
            "language": "en",
            "bounding_box": [0, 0, 1, 1],
        },),
        processing_status=status,
    )


def test_completed_ocr_answers_text_question_without_vlm():
    result = LocalAnswerPipeline._answer_from_ocr(
        "What text do you see?", "en", (evidence(),), NOW,
    )
    assert result is not None
    answer, uncertain = result
    assert "It was the best of times" in answer
    assert uncertain is True


def test_pending_frame_does_not_use_partial_ocr_fast_path():
    result = LocalAnswerPipeline._answer_from_ocr(
        "What text do you see?", "en", (evidence("processing"),), NOW,
    )
    assert result is None
