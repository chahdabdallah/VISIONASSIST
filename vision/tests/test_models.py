from datetime import datetime, timezone, timedelta
from uuid import uuid4

import numpy as np
import pytest

from vision.storage.models import (
    FrameCandidate,
    SelectedFrame,
    OCRResult,
    DetectionResult,
    FrameRecord,
)


def sample_image():
    return np.zeros((100, 200, 3), dtype=np.uint8)


def test_frame_candidate_valid():
    frame = FrameCandidate(
        session_id=uuid4(),
        received_at=datetime.now(timezone.utc),
        image=sample_image(),
        width=200,
        height=100,
        source_participant="camera-user",
        track_sid="track-123",
    )

    assert frame.width == 200
    assert frame.height == 100


def test_frame_candidate_rejects_wrong_dimensions():
    with pytest.raises(ValueError):
        FrameCandidate(
            session_id=uuid4(),
            received_at=datetime.now(timezone.utc),
            image=sample_image(),
            width=100,
            height=100,
            source_participant="camera-user",
            track_sid="track-123",
        )


def test_frame_candidate_rejects_naive_timestamp():
    with pytest.raises(ValueError):
        FrameCandidate(
            session_id=uuid4(),
            received_at=datetime.now(),
            image=sample_image(),
            width=200,
            height=100,
            source_participant="camera-user",
            track_sid="track-123",
        )


def test_frame_candidate_rejects_non_utc_timestamp():
    with pytest.raises(ValueError):
        FrameCandidate(
            session_id=uuid4(),
            received_at=datetime.now(timezone(timedelta(hours=2))),
            image=sample_image(),
            width=200,
            height=100,
            source_participant="camera-user",
            track_sid="track-123",
        )


def test_selected_frame_valid():
    frame = SelectedFrame(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime.now(timezone.utc),
        image=sample_image(),
        sharpness_score=120.5,
        novelty_score=0.8,
        information_score=0.7,
    )

    assert frame.sharpness_score == 120.5


def test_selected_frame_rejects_nan_score():
    with pytest.raises(ValueError):
        SelectedFrame(
            frame_id=uuid4(),
            session_id=uuid4(),
            captured_at=datetime.now(timezone.utc),
            image=sample_image(),
            sharpness_score=float("nan"),
        )


def test_ocr_result_valid():
    result = OCRResult(
        text="Bonjour",
        normalized_text="bonjour",
        confidence=0.95,
        bounding_box=(10, 20, 100, 50),
        language="fr",
    )

    assert result.language == "fr"


def test_ocr_result_rejects_invalid_confidence():
    with pytest.raises(ValueError):
        OCRResult(
            text="Hello",
            normalized_text="hello",
            confidence=1.5,
            bounding_box=(10, 20, 100, 50),
            language="en",
        )


def test_detection_result_valid():
    result = DetectionResult(
        label="door",
        confidence=0.87,
        bounding_box=(10, 20, 100, 150),
        model_name="yolox",
    )

    assert result.label == "door"


def test_detection_result_rejects_invalid_box():
    with pytest.raises(ValueError):
        DetectionResult(
            label="door",
            confidence=0.87,
            bounding_box=(100, 20, 10, 150),
            model_name="yolox",
        )


def test_frame_record_valid():
    record = FrameRecord(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime.now(timezone.utc),
        image_path="protected/frames/frame.jpg",
        width=200,
        height=100,
        processing_status="pending",
    )

    assert record.processing_status == "pending"


def test_frame_record_rejects_invalid_status():
    with pytest.raises(ValueError):
        FrameRecord(
            frame_id=uuid4(),
            session_id=uuid4(),
            captured_at=datetime.now(timezone.utc),
            image_path="protected/frames/frame.jpg",
            width=200,
            height=100,
            processing_status="unknown",
        )
