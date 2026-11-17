"""Regression coverage for the successful OCR and pending-frame answer paths."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline
from backend.app.ai.retrieval_contract import VisualEvidence


NOW = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)


def evidence(status="completed", text="It was the best of times", language="en"):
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
            "text": text,
            "confidence": 0.96,
            "language": language,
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


def test_mixed_answer_uses_french_voice_for_unaccented_french_sign_text():
    segments = LocalAnswerPipeline._speech_segments(
        "Visible evidence: Sortie de secours.",
        "en",
        (evidence(text="Sortie de secours", language=None),),
    )

    assert segments == [
        ("Visible evidence: ", "en"),
        ("Sortie de secours", "fr"),
    ]


def test_object_question_without_confident_detection_defers_to_vlm():
    for language, question in (("en", "What object is that?"), ("fr", "Quel objet est-ce ?")):
        assert LocalAnswerPipeline._answer_from_detections(
            question, language, (evidence(),), NOW,
        ) is None


def test_object_question_with_detection_names_the_label():
    from dataclasses import replace

    item = replace(evidence(), objects=({"label": "cup", "confidence": 0.8},))
    answer, uncertain, source = LocalAnswerPipeline._answer_from_detections(
        "What object is that?", "en", (item,), NOW,
    )
    assert "cup" in answer
    assert uncertain is True


def test_separate_sign_words_are_not_glued_together_for_speech():
    """'DEPUIS' and 'QUAND' read as two regions must stay two spoken words."""
    from dataclasses import replace

    item = replace(evidence(text="DEPUIS", language=None), ocr=(
        {"text": "DEPUIS", "confidence": 0.97, "language": None, "bounding_box": [0, 0, 100, 15]},
        {"text": "QUAND", "confidence": 0.97, "language": None, "bounding_box": [0, 20, 100, 35]},
    ))
    segments = LocalAnswerPipeline._speech_segments(
        "Je peux lire : « DEPUIS; QUAND ». Fin.", "fr", (item,),
    )
    spoken = "".join(text for text, _ in segments)
    assert "DEPUISQUAND" not in spoken
    assert "DEPUIS; QUAND" in spoken
    assert all(lang == "fr" for _, lang in segments)
