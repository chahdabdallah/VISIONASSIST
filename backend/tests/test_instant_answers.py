"""Detector/OCR answers that avoid the slow visual model."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from backend.app.ai.labels import labels_named_in
from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline as L
from backend.app.ai.retrieval_contract import VisualEvidence

NOW = datetime(2026, 11, 16, 12, tzinfo=timezone.utc)


def frame(age=1, objects=(), ocr=(), status="completed"):
    return VisualEvidence(
        frame_id=uuid4(), session_id=uuid4(), captured_at=NOW - timedelta(seconds=age),
        processed_at=NOW if status == "completed" else None, expires_at=NOW + timedelta(hours=1),
        score=0.9, image_bytes=b"x", image_mime_type="image/jpeg", processing_status=status,
        objects=tuple({"label": l, "confidence": c} for l, c in objects),
        ocr=tuple({"text": t, "confidence": c, "language": None, "bounding_box": [0, 0, 1, 1]} for t, c in ocr),
    )


@pytest.mark.parametrize("language,question", [
    ("en", "What is this object?"), ("en", "What is that?"), ("en", "What am I holding?"),
    ("fr", "Qu'est-ce que c'est ?"), ("fr", "Quel objet est-ce ?"),
])
def test_object_questions_answered_by_detector(language, question):
    answer, uncertain, source = L._answer_from_detections(
        question, language, (frame(objects=[("cup", 0.8), ("dining table", 0.6)]),), NOW)
    assert source == "detector" and uncertain is True
    assert ("cup" if language == "en" else "tasse") in answer


def test_scene_question_lists_objects_and_clear_text_only():
    item = frame(objects=[("bottle", 0.7)], ocr=[("Silk", 0.98), ("BARHAREIREL", 0.6)])
    answer, _, _ = L._answer_from_detections("What is in front of me?", "en", (item,), NOW)
    assert "bottle" in answer and "Silk" in answer and "BARHAREIREL" not in answer


@pytest.mark.parametrize("language,question,word", [
    ("en", "Did you see a cup earlier?", "cup"),
    ("fr", "As-tu vu une tasse ?", "tasse"),
])
def test_memory_question_names_object_with_time(language, question, word):
    answer, _, _ = L._answer_from_detections(
        question, language, (frame(age=40, objects=[("cup", 0.8)]),), NOW)
    assert word in answer and ("40" in answer)


def test_memory_question_moments_ago_is_still_past_tense():
    answer, _, _ = L._answer_from_detections(
        "Did you see a cup?", "en", (frame(age=3, objects=[("cup", 0.8)]),), NOW)
    assert "a few seconds ago" in answer


def test_unanalysed_frame_defers_to_visual_model():
    assert L._answer_from_detections("What is this?", "en", (frame(status="processing"),), NOW) is None


def test_unrelated_question_is_not_answered_by_detector():
    assert L._answer_from_detections(
        "What colour is the wall?", "en", (frame(objects=[("cup", 0.8)]),), NOW) is None


@pytest.mark.parametrize("language,question", [
    ("en", "What does this say?"), ("en", "What's written here?"), ("en", "Read this"),
    ("en", "What does the sign say?"), ("fr", "Que dit ce panneau ?"),
    ("fr", "Qu'est-ce qui est écrit ?"), ("fr", "Qu'est-ce que ça dit ?"),
])
def test_reading_questions(language, question):
    assert L._text_question(question, language)


@pytest.mark.parametrize("text,labels", [
    ("As-tu vu une tasse ?", {"cup"}), ("Is there a mug?", {"cup"}),
    ("Y a-t-il une bouteille ?", {"bottle"}), ("Did I pass people?", {"person"}),
    ("Was there a sign that said exit?", {"exit sign"}),
])
def test_spoken_words_map_to_detector_labels(text, labels):
    assert labels <= labels_named_in(text)


def test_model_reply_validation():
    ok = {"response": '{"evidence": "A cup.", "uncertainty": "Dim light.", "extra": 1}', "done_reason": "stop"}
    assert L._parse_model_fields(ok, "en") == {"evidence": "A cup.", "uncertainty": "Dim light."}
    for bad in ({"response": '{"evidence": "A cup."}'}, {"response": "A cup."},
                {"response": '{"evidence": "A", "uncertainty": "B"}', "done_reason": "length"}):
        assert L._parse_model_fields(bad, "en") is None


def test_object_answer_votes_over_frames_of_the_moment():
    """YOLOX-nano calls a cup "toilet" or "vase" in single frames; the label
    seen across the moment's frames wins and the pointing hand is ignored."""
    frames = (
        frame(age=1.0, objects=[("cup", 0.62), ("person", 0.7)]),
        frame(age=1.4, objects=[("toilet", 0.41), ("person", 0.66)]),
        frame(age=0.6, objects=[("cup", 0.55), ("vase", 0.4)]),
    )
    answer, _, source = L._answer_from_detections("What object is that?", "en", frames, NOW)
    assert source == "detector"
    assert "cup" in answer
    assert "toilet" not in answer and "vase" not in answer and "person" not in answer


def test_single_confident_frame_still_answers():
    answer, _, _ = L._answer_from_detections(
        "What is this?", "en", (frame(objects=[("bottle", 0.5)]),), NOW)
    assert "bottle" in answer


def test_object_question_prefers_the_object_over_the_table_it_stands_on():
    item = frame(objects=[("dining table", 0.93), ("cup", 0.72), ("wine glass", 0.47)])
    answer, _, _ = L._answer_from_detections("What is this object?", "en", (item,), NOW)
    assert "cup" in answer and "table" not in answer


def test_scene_question_still_lists_furniture():
    item = frame(objects=[("chair", 0.8), ("dining table", 0.7)])
    answer, _, _ = L._answer_from_detections("What is in front of me?", "en", (item,), NOW)
    assert "chair" in answer and "dining table" in answer


@pytest.mark.parametrize("language,question", [
    ("fr", "Que vois-tu devant moi ?"), ("en", "What do you see in front of me?"),
])
def test_scene_question_keeps_furniture_even_if_it_also_reads_like_an_object_question(language, question):
    item = frame(objects=[("chair", 0.89), ("microwave", 0.72)])
    answer, _, _ = L._answer_from_detections(question, language, (item,), NOW)
    assert ("chaise" if language == "fr" else "chair") in answer


def test_memory_reading_quotes_each_sign_once():
    """Live run answered "EXIT; EXT": two frames of one sign, one misread."""
    frames = (
        frame(age=5, ocr=[("EXIT", 0.95)]),
        frame(age=6, ocr=[("EXT", 0.86)]),
        frame(age=7, ocr=[("ROOM 204", 0.9)]),
    )
    answer, _ = L._answer_from_ocr("What did the signs say?", "en", frames, NOW, memory=True)
    assert "EXIT" in answer and "EXT;" not in answer and "EXT”" not in answer
    assert "ROOM 204" in answer
    single, _ = L._answer_from_ocr("What did the sign we just saw say?", "en", frames, NOW, memory=True)
    assert "EXIT" in single and "ROOM 204" not in single


def test_different_words_are_not_merged():
    readings = L._distinct_readings([
        {"text": "Silk", "confidence": 0.9}, {"text": "Milk", "confidence": 0.9},
    ])
    assert readings == ["Silk", "Milk"]
