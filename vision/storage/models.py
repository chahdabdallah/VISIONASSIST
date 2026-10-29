from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID
from typing import Optional

import numpy as np


def validate_timestamp(value: datetime):
    if not isinstance(value, datetime):
        raise TypeError("Timestamp must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp must include UTC timezone")
    if value.utcoffset().total_seconds() != 0:
        raise ValueError("Timestamp must be in UTC")


def validate_image(image: np.ndarray):
    if not isinstance(image, np.ndarray):
        raise TypeError("Image must be a NumPy array")
    if image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("Image must have 3 color channels")
    if image.dtype != np.uint8:
        raise ValueError("Image must use uint8 pixels")
    if image.shape[0] == 0 or image.shape[1] == 0:
        raise ValueError("Image cannot be empty")


def validate_uuid(value: UUID, name: str):
    if not isinstance(value, UUID):
        raise TypeError(f"{name} must be a UUID")


def validate_confidence(value: float):
    if not isinstance(value, (int, float)):
        raise TypeError("Confidence must be numeric")
    if not 0 <= value <= 1:
        raise ValueError("Confidence must be between 0 and 1")


@dataclass
class FrameCandidate:
    session_id: UUID
    received_at: datetime
    image: np.ndarray
    width: int
    height: int
    source_participant: str
    track_sid: str

    def __post_init__(self):
        validate_uuid(self.session_id, "session_id")
        validate_timestamp(self.received_at)
        validate_image(self.image)

        if self.width <= 0 or self.height <= 0:
            raise ValueError("Frame dimensions must be positive")
        if self.image.shape[:2] != (self.height, self.width):
            raise ValueError("Frame dimensions do not match image")
        if not self.source_participant or not self.track_sid:
            raise ValueError("Participant and track identifiers are required")


@dataclass
class SelectedFrame:
    frame_id: UUID
    session_id: UUID
    captured_at: datetime
    image: np.ndarray
    sharpness_score: Optional[float] = None
    novelty_score: Optional[float] = None
    information_score: Optional[float] = None

    def __post_init__(self):
        validate_uuid(self.frame_id, "frame_id")
        validate_uuid(self.session_id, "session_id")
        validate_timestamp(self.captured_at)
        validate_image(self.image)

        for score in (
            self.sharpness_score,
            self.novelty_score,
            self.information_score,
        ):
            if score is not None:
                if not isinstance(score, (int, float)):
                    raise TypeError("Frame scores must be numeric")
                if not np.isfinite(score):
                    raise ValueError("Frame scores must be finite")


@dataclass
class OCRResult:
    text: str
    normalized_text: str
    confidence: float
    bounding_box: tuple[float, float, float, float]
    language: Optional[str] = None

    def __post_init__(self):
        validate_confidence(self.confidence)
        validate_bounding_box(self.bounding_box)

        if self.language is not None and self.language not in ("en", "fr"):
            raise ValueError("OCR language must be en or fr")


@dataclass
class DetectionResult:
    label: str
    confidence: float
    bounding_box: tuple[float, float, float, float]
    model_name: str

    def __post_init__(self):
        validate_confidence(self.confidence)
        validate_bounding_box(self.bounding_box)
        if not self.label or not self.model_name:
            raise ValueError("Detection label and model name are required")


def validate_bounding_box(box):
    if len(box) != 4:
        raise ValueError("Bounding box must have four coordinates")

    x1, y1, x2, y2 = box

    if not all(isinstance(v, (int, float)) and np.isfinite(v) for v in box):
        raise ValueError("Bounding box coordinates must be finite numbers")
    if x1 < 0 or y1 < 0 or x2 <= x1 or y2 <= y1:
        raise ValueError("Invalid bounding box coordinates")


@dataclass
class FrameRecord:
    frame_id: UUID
    session_id: UUID
    captured_at: datetime
    image_path: str
    width: int
    height: int
    processing_status: str

    def __post_init__(self):
        validate_uuid(self.frame_id, "frame_id")
        validate_uuid(self.session_id, "session_id")
        validate_timestamp(self.captured_at)

        if not self.image_path:
            raise ValueError("Image path is required")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Frame dimensions must be positive")
        if self.processing_status not in (
            "pending",
            "processing",
            "completed",
            "failed",
        ):
            raise ValueError("Invalid processing status")
