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


def _sign_frame(text, seconds_before, confidence=0.97):
    from dataclasses import replace

    return replace(
        evidence(text=text, language=None),
        captured_at=NOW - timedelta(seconds=seconds_before),
        ocr=({"text": text, "confidence": confidence, "language": None,
              "bounding_box": [0, 0, 1, 1]},),
    )


def test_cut_off_sign_is_completed_from_neighbouring_frames():
    frames = (_sign_frame("CHOOL", 2), _sign_frame("SCHOOL", 3), _sign_frame("SCHOO", 4))
    answer, _ = LocalAnswerPipeline._answer_from_ocr("What does the sign say?", "en", frames, NOW)
    assert "SCHOOL" in answer and "CHOOL;" not in answer and "“CHOOL" not in answer


def test_misread_letter_is_outvoted_by_other_frames():
    frames = (_sign_frame("EXTT", 2), _sign_frame("EXIT", 3), _sign_frame("EXIT", 4))
    answer, _ = LocalAnswerPipeline._answer_from_ocr("What does the sign say?", "en", frames, NOW)
    assert "EXIT" in answer and "EXTT" not in answer


def test_consensus_never_uses_unclear_or_old_frames_or_different_text():
    unclear = (_sign_frame("CHOOL", 2), _sign_frame("SCHOOL", 3, confidence=0.5))
    assert LocalAnswerPipeline._consensus_readings(["CHOOL"], unclear) == ["CHOOL"]
    old = (_sign_frame("CHOOL", 2), _sign_frame("SCHOOL", 40))
    assert LocalAnswerPipeline._consensus_readings(["CHOOL"], old) == ["CHOOL"]
    other_sign = (_sign_frame("EXIT", 2), _sign_frame("EXIT ONLY HERE", 3))
    assert LocalAnswerPipeline._consensus_readings(["EXIT"], other_sign) == ["EXIT"]
    single = (_sign_frame("EXTT", 2), _sign_frame("EXIT", 3))   # 1 vs 1: no majority
    assert LocalAnswerPipeline._consensus_readings(["EXTT"], single) == ["EXTT"]
