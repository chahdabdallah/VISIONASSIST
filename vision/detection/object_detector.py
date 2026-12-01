"""Local, CPU-compatible YOLOX-Nano object detection for BGR video frames."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
import time

import numpy as np

from vision.interfaces import ObjectDetector
from vision.storage.models import DetectionResult, validate_image


COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train",
    "truck", "boat", "traffic light", "fire hydrant", "stop sign",
    "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep",
    "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
    "sports ball", "kite", "baseball bat", "baseball glove", "skateboard",
    "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv",
    "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
    "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
)


class YOLOXObjectDetector(ObjectDetector):
    """Loads a local YOLOX-Nano checkpoint once and returns COCO detections."""

    input_size = (416, 416)
    nms_threshold = 0.65

    def __init__(
        self,
        *,
        checkpoint: str | Path,
        confidence: float = 0.35,
        model=None,
        predictor: Callable[[np.ndarray], Sequence[tuple]] | None = None,
    ):
        if not 0 <= confidence <= 1:
            raise ValueError("confidence must be between zero and one")
        self.checkpoint = Path(checkpoint)
        self.confidence = float(confidence)
        self._model = model
        self._predictor = predictor
        self.last_duration_ms: float | None = None

    @property
    def model_name(self) -> str:
        return "YOLOX-Nano COCO"

    def _load(self):
        if self._model is not None:
            return self._model
        if not self.checkpoint.is_file():
            raise RuntimeError(f"YOLOX checkpoint is missing: {self.checkpoint}")
        import torch
        from yolox.exp import get_exp

        model = get_exp(None, "yolox-nano").get_model()
        checkpoint = torch.load(
            self.checkpoint, map_location="cpu", weights_only=False
        )
        model.load_state_dict(checkpoint.get("model", checkpoint))
        model.eval()
        self._model = model
        return model

    def _infer(self, image: np.ndarray) -> list[tuple]:
        """Letterbox, infer, apply NMS, and restore source coordinates."""
        import torch
        from yolox.data.data_augment import ValTransform
        from yolox.utils import postprocess

        height, width = image.shape[:2]
        ratio = min(self.input_size[0] / height, self.input_size[1] / width)
        transformed, _ = ValTransform(legacy=False)(image, None, self.input_size)
        tensor = torch.from_numpy(transformed).unsqueeze(0).float()
        with torch.no_grad():
            outputs = postprocess(
                self._load()(tensor), len(COCO_CLASSES), self.confidence,
                self.nms_threshold,
            )[0]
        if outputs is None:
            return []
        return [
            (tuple(float(value / ratio) for value in row[:4].tolist()),
             float(row[4] * row[5]), int(row[6]))
            for row in outputs
        ]

    def detect(self, image: np.ndarray) -> Sequence[DetectionResult]:
        validate_image(image)
        started = time.perf_counter()
        raw = (
            self._predictor(image)
            if self._predictor is not None
            else self._infer(image)
        )
        results = []
        for box, score, label in raw:
            try:
                x1, y1, x2, y2 = (float(value) for value in box)
                x1, y1 = max(0.0, x1), max(0.0, y1)
                x2 = min(float(image.shape[1]), x2)
                y2 = min(float(image.shape[0]), y2)
                score, label = float(score), int(label)
                if (
                    score >= self.confidence
                    and x2 > x1
                    and y2 > y1
                    and 0 <= label < len(COCO_CLASSES)
                ):
                    results.append(
                        DetectionResult(
                            COCO_CLASSES[label], score,
                            (x1, y1, x2, y2), self.model_name,
                        )
                    )
            except (TypeError, ValueError):
                continue
        self.last_duration_ms = (time.perf_counter() - started) * 1000
        return results
