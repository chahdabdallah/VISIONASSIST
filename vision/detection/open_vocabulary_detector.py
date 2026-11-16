"""Local YOLO-World detection for accessibility-relevant open vocabulary labels.

YOLO-World is prompted with a deliberate, bounded vocabulary.  It is not an
"recognize everything" model and its results must never be treated as a
navigation or safety guarantee.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
import time

import numpy as np

from vision.interfaces import ObjectDetector
from vision.storage.models import DetectionResult, validate_image


# These are deliberately concrete nouns/phrases that support the app's visual
# assistance use cases.  Deployments may replace them through configuration.
DEFAULT_ACCESSIBILITY_CLASSES = (
    "door", "doorway", "open door", "closed door", "glass door",
    "stairs", "staircase", "elevator", "escalator", "ramp", "handrail",
    "exit sign", "entrance sign", "crosswalk", "curb", "sidewalk",
    "person", "wheelchair", "bicycle", "motorcycle", "car", "bus", "truck",
    "traffic light", "stop sign", "bench", "chair", "table", "counter",
    "bottle", "cup", "phone", "backpack", "book", "dog",
)


class YOLOWorldDetector(ObjectDetector):
    """CPU/GPU-capable local detector prompted with accessibility labels.

    Weight acquisition is intentionally separate from inference.  A worker
    never performs an uncontrolled network download at session start.
    """

    def __init__(
        self,
        *,
        checkpoint: str | Path,
        classes: Sequence[str] = DEFAULT_ACCESSIBILITY_CLASSES,
        confidence: float = 0.35,
        model=None,
        predictor: Callable[[np.ndarray], Sequence[tuple]] | None = None,
    ):
        if not 0 <= confidence <= 1:
            raise ValueError("confidence must be between zero and one")
        normalized = tuple(item.strip().casefold() for item in classes if item.strip())
        if not normalized:
            raise ValueError("at least one open-vocabulary class is required")
        if len(set(normalized)) != len(normalized):
            raise ValueError("open-vocabulary classes must be unique")
        self.checkpoint = Path(checkpoint)
        self.classes = normalized
        self.confidence = float(confidence)
        self._model = model
        self._predictor = predictor
        self.last_duration_ms: float | None = None
        self._load_error: RuntimeError | None = None

    @property
    def model_name(self) -> str:
        return "YOLO-World v2 accessibility vocabulary"

    def _load(self):
        if self._model is not None:
            return self._model
        # A failed load (missing/corrupt weights) is permanent for this
        # worker: do not retry, and never download weights, on every frame.
        if self._load_error is not None:
            raise self._load_error
        try:
            return self._load_once()
        except Exception as exc:
            self._load_error = (
                exc if isinstance(exc, RuntimeError)
                else RuntimeError(f"YOLO-World could not be loaded: {exc}")
            )
            raise self._load_error from None

    @staticmethod
    def _verify_clip_checkpoint(path: Path, url: str):
        """Reject a truncated text encoder instead of letting clip re-download it."""
        import hashlib

        expected = url.split("/")[-2]
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError(
                "YOLO-World's local CLIP text encoder is incomplete or corrupt: "
                f"{path} ({path.stat().st_size} bytes). Delete it and run "
                "vision/scripts/install_yolo_world.ps1 -IncludeTextEncoder."
            )

    def _load_once(self):
        if not self.checkpoint.is_file():
            raise RuntimeError(
                "YOLO-World checkpoint is missing: "
                f"{self.checkpoint}. Run vision/scripts/install_yolo_world.ps1 first."
            )
        try:
            from ultralytics import YOLOWorld
            import clip
            from ultralytics.utils import WEIGHTS_DIR
        except ImportError as exc:
            raise RuntimeError(
                "YOLO-World runtime is not installed. "
                "Run vision/scripts/install_yolo_world.ps1 first."
            ) from exc
        # ``clip/__init__.py`` re-exports only its ``__all__`` names, so the
        # model URL table lives on the ``clip.clip`` submodule.
        models = getattr(clip, "_MODELS", None)
        if models is None:
            from clip import clip as clip_module
            models = clip_module._MODELS
        clip_filename = Path(models["ViT-B/32"]).name
        clip_checkpoint = Path(WEIGHTS_DIR) / "clip" / clip_filename
        if not clip_checkpoint.is_file():
            raise RuntimeError(
                "YOLO-World's local CLIP text encoder is missing: "
                f"{clip_checkpoint}. Run vision/scripts/install_yolo_world.ps1 "
                "with -IncludeTextEncoder before enabling open-vocabulary detection."
            )
        self._verify_clip_checkpoint(clip_checkpoint, models["ViT-B/32"])
        model = YOLOWorld(str(self.checkpoint))
        model.set_classes(list(self.classes))
        self._model = model
        return model

    def _infer(self, image: np.ndarray) -> list[tuple]:
        # Ultralytics accepts numpy BGR images and returns xyxy coordinates in
        # the original image coordinate system.
        result = self._load().predict(
            source=image,
            conf=self.confidence,
            verbose=False,
            device="cpu",
        )[0]
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return []
        names = result.names
        return [
            (
                tuple(float(value) for value in box.tolist()),
                float(score),
                str(names[int(class_id)]).casefold(),
            )
            for box, score, class_id in zip(
                boxes.xyxy.cpu().tolist(), boxes.conf.cpu().tolist(), boxes.cls.cpu().tolist()
            )
        ]

    def detect(self, image: np.ndarray) -> Sequence[DetectionResult]:
        validate_image(image)
        started = time.perf_counter()
        raw = self._predictor(image) if self._predictor is not None else self._infer(image)
        results = []
        for box, score, label in raw:
            try:
                x1, y1, x2, y2 = (float(value) for value in box)
                x1, y1 = max(0.0, x1), max(0.0, y1)
                x2 = min(float(image.shape[1]), x2)
                y2 = min(float(image.shape[0]), y2)
                score = float(score)
                label = str(label).strip().casefold()
                if score >= self.confidence and label and x2 > x1 and y2 > y1:
                    results.append(DetectionResult(label, score, (x1, y1, x2, y2), self.model_name))
            except (TypeError, ValueError):
                continue
        self.last_duration_ms = (time.perf_counter() - started) * 1000
        return results
