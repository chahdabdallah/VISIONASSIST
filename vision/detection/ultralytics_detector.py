"""Accurate local detection: YOLO11 (COCO) confirmed by YOLOE (open vocabulary).

The small YOLOX-Nano model misnamed everyday objects in real camera frames
(a lidded mug as "toilet", a painting as "horse"). This backend runs two
stronger CPU models and only reports what is reliable:

* ``primary``   - YOLO11-s, trained on the 80 COCO classes (cups, chairs...).
* ``secondary`` - YOLOE-11-s with a fixed, pre-encoded vocabulary (the COCO
  classes plus doors, stairs, signs, paintings, mugs...). Its text
  embeddings are stored in the checkpoint, so no text encoder and no network
  access are needed at run time.

A label is reported when both models agree on an overlapping box, when one
model is very confident, or when it is a label only the open-vocabulary model
knows (a door, a painting). People are always kept: the privacy redaction of
stored frames relies on their boxes.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
import time

import numpy as np

from vision.interfaces import ObjectDetector
from vision.storage.models import DetectionResult, validate_image

# Several prompts per concept improve open-vocabulary recall; report one name.
DEFAULT_ALIASES = {
    "framed painting": "painting",
    "portrait painting": "painting",
    "picture frame": "picture",
    "doorway": "door",
    "staircase": "stairs",
    "wristwatch": "watch",
    "cooking pot": "pot",
    "frying pan": "pan",
    "computer monitor": "monitor",
}

# Labels that name the same thing in the two models' vocabularies.
_SAME = {
    "mug": "cup",
    "table": "dining table",
    "sofa": "couch",
    "monitor": "tv",
    "flower": "potted plant",
    "water bottle": "bottle",
}


def _same(label: str) -> str:
    return _SAME.get(label, label)


def _iou(left, right) -> float:
    ax1, ay1, ax2, ay2 = left
    bx1, by1, bx2, by2 = right
    width = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    height = max(0.0, min(ay2, by2) - max(ay1, by1))
    intersection = width * height
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - intersection
    return intersection / union if union > 0 else 0.0


class UltralyticsDetector(ObjectDetector):
    """One Ultralytics checkpoint (YOLO11 or a saved YOLOE vocabulary)."""

    def __init__(
        self,
        *,
        checkpoint: str | Path,
        confidence: float = 0.25,
        name: str,
        aliases: Mapping[str, str] | None = None,
        model=None,
        predictor: Callable[[np.ndarray], Sequence[tuple]] | None = None,
        image_size: int = 640,
    ):
        if not 0 <= confidence <= 1:
            raise ValueError("confidence must be between zero and one")
        self.checkpoint = Path(checkpoint)
        self.confidence = float(confidence)
        self.name = name
        self.aliases = dict(DEFAULT_ALIASES if aliases is None else aliases)
        self.image_size = int(image_size)
        self._model = model
        self._predictor = predictor
        self._load_error: RuntimeError | None = None
        self.last_duration_ms: float | None = None

    @property
    def model_name(self) -> str:
        return self.name

    @property
    def labels(self) -> frozenset[str]:
        """Every label this model can report (after aliasing)."""
        names = getattr(self._load(), "names", {}) or {}
        values = names.values() if isinstance(names, dict) else names
        return frozenset(
            self.aliases.get(str(value).casefold(), str(value).casefold()) for value in values
        )

    def _load(self):
        if self._model is not None:
            return self._model
        if self._load_error is not None:
            raise self._load_error
        try:
            if not self.checkpoint.is_file():
                raise RuntimeError(f"Detector checkpoint is missing: {self.checkpoint}")
            from ultralytics import YOLO

            self._model = YOLO(str(self.checkpoint))
            return self._model
        except Exception as exc:
            self._load_error = (
                exc if isinstance(exc, RuntimeError)
                else RuntimeError(f"{self.name} could not be loaded: {exc}")
            )
            raise self._load_error from None

    def _infer(self, image: np.ndarray) -> list[tuple]:
        result = self._load().predict(
            source=image, conf=self.confidence, imgsz=self.image_size,
            verbose=False, device="cpu",
        )[0]
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return []
        names = result.names
        return [
            (tuple(float(v) for v in box), float(score), str(names[int(class_id)]))
            for box, score, class_id in zip(
                boxes.xyxy.cpu().tolist(), boxes.conf.cpu().tolist(), boxes.cls.cpu().tolist()
            )
        ]

    def detect(self, image: np.ndarray) -> Sequence[DetectionResult]:
        validate_image(image)
        started = time.perf_counter()
        raw = self._predictor(image) if self._predictor is not None else self._infer(image)
        results = []
        height, width = image.shape[:2]
        for box, score, label in raw:
            try:
                x1, y1, x2, y2 = (float(value) for value in box)
                x1, y1 = max(0.0, x1), max(0.0, y1)
                x2, y2 = min(float(width), x2), min(float(height), y2)
                score = float(score)
                label = str(label).strip().casefold()
                label = self.aliases.get(label, label)
                if score >= self.confidence and label and x2 > x1 and y2 > y1:
                    results.append(DetectionResult(label, score, (x1, y1, x2, y2), self.name))
            except (TypeError, ValueError):
                continue
        self.last_duration_ms = (time.perf_counter() - started) * 1000
        return results


class ConsensusDetector(ObjectDetector):
    """Report a label only when it is reliable (see the module docstring)."""

    def __init__(
        self,
        primary: ObjectDetector,
        secondary: ObjectDetector,
        *,
        primary_labels: frozenset[str] | None = None,
        agree_iou: float = 0.3,
        solo_confidence: float = 0.75,
        open_only_confidence: float = 0.5,
        person_confidence: float = 0.35,
    ):
        self.primary = primary
        self.secondary = secondary
        self._primary_labels = primary_labels
        self.agree_iou = agree_iou
        self.solo_confidence = solo_confidence
        self.open_only_confidence = open_only_confidence
        self.person_confidence = person_confidence
        self.last_duration_ms: float | None = None

    @property
    def model_name(self) -> str:
        return "YOLO11s + YOLOE consensus"

    def _primary_vocabulary(self) -> frozenset[str]:
        if self._primary_labels is None:
            labels = getattr(self.primary, "labels", None)
            self._primary_labels = frozenset(labels) if labels else frozenset()
        return self._primary_labels

    def detect(self, image: np.ndarray) -> Sequence[DetectionResult]:
        validate_image(image)
        started = time.perf_counter()
        first = list(self.primary.detect(image))
        second = list(self.secondary.detect(image))
        known = {_same(label) for label in self._primary_vocabulary()}
        accepted: list[DetectionResult] = []
        matched_second: set[int] = set()

        for item in first:
            partners = [
                index for index, other in enumerate(second)
                if _same(other.label) == _same(item.label)
                and _iou(other.bounding_box, item.bounding_box) >= self.agree_iou
            ]
            matched_second.update(partners)
            agreed = bool(partners)
            threshold = self.person_confidence if item.label == "person" else self.solo_confidence
            if agreed or item.confidence >= threshold:
                confidence = max([item.confidence] + [second[i].confidence for i in partners])
                accepted.append(DetectionResult(
                    item.label, min(1.0, confidence), item.bounding_box, self.model_name,
                ))

        for index, item in enumerate(second):
            if index in matched_second:
                continue
            if item.label == "person":
                threshold = self.person_confidence
            elif _same(item.label) in known:
                # The COCO model knows this object and did not see it there.
                threshold = self.solo_confidence
            else:
                threshold = self.open_only_confidence   # doors, stairs, paintings...
            if item.confidence >= threshold:
                accepted.append(DetectionResult(
                    item.label, item.confidence, item.bounding_box, self.model_name,
                ))

        # One report per object: drop same-name duplicates of the same box.
        unique: list[DetectionResult] = []
        for item in sorted(accepted, key=lambda value: value.confidence, reverse=True):
            if any(
                _same(item.label) == _same(kept.label)
                and _iou(item.bounding_box, kept.bounding_box) >= 0.5
                for kept in unique
            ):
                continue
            unique.append(item)
        self.last_duration_ms = (time.perf_counter() - started) * 1000
        return unique
