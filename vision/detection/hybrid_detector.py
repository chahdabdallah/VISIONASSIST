"""Merge fixed-class and open-vocabulary observations without duplicate boxes."""
from __future__ import annotations

from collections.abc import Sequence
import logging

import numpy as np

from vision.interfaces import ObjectDetector
from vision.storage.models import DetectionResult, validate_image

logger = logging.getLogger(__name__)


def _iou(left: DetectionResult, right: DetectionResult) -> float:
    ax1, ay1, ax2, ay2 = left.bounding_box
    bx1, by1, bx2, by2 = right.bounding_box
    width = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    height = max(0.0, min(ay2, by2) - max(ay1, by1))
    intersection = width * height
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - intersection
    return intersection / union if union > 0 else 0.0


class HybridAccessibilityDetector(ObjectDetector):
    """Runs two local detectors and keeps the strongest overlapping label."""

    def __init__(self, fixed_detector: ObjectDetector, open_vocabulary_detector: ObjectDetector, *, iou_threshold: float = 0.65):
        if not 0 < iou_threshold <= 1:
            raise ValueError("iou_threshold must be between zero and one")
        self.fixed_detector = fixed_detector
        self.open_vocabulary_detector = open_vocabulary_detector
        self.iou_threshold = iou_threshold
        self.last_duration_ms: float | None = None
        self.last_open_vocabulary_error: str | None = None

    def detect(self, image: np.ndarray) -> Sequence[DetectionResult]:
        validate_image(image)
        started = __import__("time").perf_counter()
        candidates = list(self.fixed_detector.detect(image))
        try:
            candidates.extend(self.open_vocabulary_detector.detect(image))
            self.last_open_vocabulary_error = None
        except Exception as exc:
            # Preserve the already-working fixed detector while making the
            # unavailable open-vocabulary model visible in worker logs.
            # Log once per distinct error, not once per camera frame.
            if self.last_open_vocabulary_error != type(exc).__name__:
                logger.warning("Open-vocabulary detector unavailable: %s", exc)
            self.last_open_vocabulary_error = type(exc).__name__
        accepted: list[DetectionResult] = []
        for item in sorted(candidates, key=lambda value: value.confidence, reverse=True):
            if any(item.label.casefold() == kept.label.casefold() and _iou(item, kept) >= self.iou_threshold for kept in accepted):
                continue
            accepted.append(item)
        self.last_duration_ms = (__import__("time").perf_counter() - started) * 1000
        return accepted
