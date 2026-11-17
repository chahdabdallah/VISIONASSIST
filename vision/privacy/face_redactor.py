"""Detect and irreversibly pixelate likely face regions before frame storage.

This is a lightweight privacy aid, not a face-recognition system or a
guaranteed anonymizer. The source frame is never modified in place.
"""

from __future__ import annotations

from dataclasses import dataclass
import threading

import cv2
import numpy as np


@dataclass(frozen=True)
class RedactionResult:
    image: np.ndarray
    faces_redacted: int


class FaceRedactor:
    """Use OpenCV's local frontal/profile cascades to pixelate face regions."""

    def __init__(self, *, cascades=None, detection_max_dimension=512):
        if cascades is None:
            root = cv2.data.haarcascades
            cascades = (
                cv2.CascadeClassifier(root + "haarcascade_frontalface_default.xml"),
                cv2.CascadeClassifier(root + "haarcascade_profileface.xml"),
            )
        if not cascades or any(cascade is None or cascade.empty() for cascade in cascades):
            raise RuntimeError("OpenCV face-detection cascades are unavailable")
        if detection_max_dimension < 160:
            raise ValueError("detection_max_dimension must be at least 160")
        self.cascades = tuple(cascades)
        self.detection_max_dimension = int(detection_max_dimension)
        # OpenCV cascades are not thread-safe: the save thread and the
        # analysis-refinement thread used the same cascade at once and
        # OpenCV raised "scaleIdx < scaleData->size()" (refinement skipped).
        self._lock = threading.Lock()

    @staticmethod
    def _overlap(a, b):
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        left, top = max(ax, bx), max(ay, by)
        right, bottom = min(ax + aw, bx + bw), min(ay + ah, by + bh)
        intersection = max(0, right - left) * max(0, bottom - top)
        union = aw * ah + bw * bh - intersection
        return intersection / union if union else 0.0

    def _detect(self, gray):
        with self._lock:
            return self._detect_unlocked(gray)

    def _detect_unlocked(self, gray):
        height, width = gray.shape[:2]
        scale = min(1.0, self.detection_max_dimension / max(height, width))
        sample = (
            gray if scale == 1.0 else cv2.resize(
                gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA,
            )
        )
        found = []
        for index, cascade in enumerate(self.cascades):
            detections = cascade.detectMultiScale(
                sample, scaleFactor=1.1, minNeighbors=5,
                flags=cv2.CASCADE_SCALE_IMAGE, minSize=(24, 24),
            )
            for x, y, box_width, box_height in detections:
                found.append((
                    int(round(x / scale)), int(round(y / scale)),
                    int(round(box_width / scale)), int(round(box_height / scale)),
                ))
            if index == 1:
                for x, y, box_width, box_height in cascade.detectMultiScale(
                    cv2.flip(sample, 1), scaleFactor=1.1, minNeighbors=5,
                    flags=cv2.CASCADE_SCALE_IMAGE, minSize=(24, 24),
                ):
                    x = sample.shape[1] - x - box_width
                    found.append((
                        int(round(x / scale)), int(round(y / scale)),
                        int(round(box_width / scale)), int(round(box_height / scale)),
                    ))

        unique = []
        for box in sorted(found, key=lambda value: -(value[2] * value[3])):
            if not any(self._overlap(box, other) >= 0.35 for other in unique):
                unique.append(box)
        return unique

    @staticmethod
    def _expanded(box, width, height):
        x, y, box_width, box_height = box
        left = max(0, x - round(box_width * 0.2))
        top = max(0, y - round(box_height * 0.3))
        right = min(width, x + box_width + round(box_width * 0.2))
        bottom = min(height, y + box_height + round(box_height * 0.35))
        return left, top, right, bottom

    @staticmethod
    def _pixelate(region):
        height, width = region.shape[:2]
        small = cv2.resize(
            region, (max(1, width // 12), max(1, height // 12)),
            interpolation=cv2.INTER_AREA,
        )
        return cv2.resize(small, (width, height), interpolation=cv2.INTER_NEAREST)

    @staticmethod
    def _inside_person(box, person_boxes):
        """True when the face box centre lies inside a detected person."""
        x, y, width, height = box
        cx, cy = x + width / 2, y + height / 2
        for left, top, right, bottom in person_boxes:
            margin_x = (right - left) * 0.1
            margin_y = (bottom - top) * 0.1
            if (left - margin_x <= cx <= right + margin_x
                    and top - margin_y <= cy <= bottom + margin_y
                    and width <= (right - left) * 1.2):
                return True
        return False

    def redact(self, image, *, person_boxes=None):
        """Pixelate likely faces.

        ``person_boxes`` (x1, y1, x2, y2) from the object detector gate the
        cascade: Haar cascades fire on cups, carpets and posters, so when a
        detector ran, only face candidates inside a detected person are
        redacted. ``None`` means no detector result is available and every
        cascade match is redacted (conservative fallback).
        """
        if (
            not isinstance(image, np.ndarray) or image.dtype != np.uint8
            or image.ndim != 3 or image.shape[2] != 3 or not image.size
        ):
            raise ValueError("Face redaction requires a non-empty uint8 BGR image")

        output = image.copy()
        if person_boxes is not None and not list(person_boxes):
            return RedactionResult(output, 0)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        boxes = self._detect(gray)
        if person_boxes is not None:
            boxes = [box for box in boxes if self._inside_person(box, person_boxes)]
        height, width = image.shape[:2]
        for box in boxes:
            left, top, right, bottom = self._expanded(box, width, height)
            if right <= left or bottom <= top:
                continue
            output[top:bottom, left:right] = self._pixelate(
                output[top:bottom, left:right],
            )
        return RedactionResult(output, len(boxes))
