import numpy as np
import pytest

from vision.detection.hybrid_detector import HybridAccessibilityDetector
from vision.detection.open_vocabulary_detector import YOLOWorldDetector
from vision.storage.models import DetectionResult


def image():
    return np.zeros((100, 200, 3), dtype=np.uint8)


def test_prompted_door_is_preserved_and_clipped():
    detector = YOLOWorldDetector(
        checkpoint="unused.pt",
        classes=("door", "stairs"),
        confidence=0.5,
        predictor=lambda _: [((-10, 2, 220, 90), 0.91, "Door"), ((1, 1, 2, 2), 0.2, "stairs")],
    )

    results = detector.detect(image())

    assert [(value.label, value.confidence, value.bounding_box) for value in results] == [
        ("door", 0.91, (0.0, 2.0, 200.0, 90.0))
    ]
    assert results[0].model_name == "YOLO-World v2 accessibility vocabulary"


def test_missing_open_vocabulary_checkpoint_has_actionable_error():
    detector = YOLOWorldDetector(checkpoint="does-not-exist.pt")

    with pytest.raises(RuntimeError, match="install_yolo_world"):
        detector.detect(image())


def test_empty_or_duplicate_classes_are_rejected():
    with pytest.raises(ValueError, match="at least one"):
        YOLOWorldDetector(checkpoint="unused.pt", classes=())
    with pytest.raises(ValueError, match="unique"):
        YOLOWorldDetector(checkpoint="unused.pt", classes=("door", "Door"))


class Detector:
    def __init__(self, rows):
        self.rows = rows

    def detect(self, _):
        return self.rows


def test_hybrid_deduplicates_same_label_and_overlap_but_keeps_distinct_labels():
    fixed = Detector([
        DetectionResult("person", 0.7, (0, 0, 40, 40), "YOLOX"),
        DetectionResult("chair", 0.9, (50, 0, 90, 40), "YOLOX"),
    ])
    open_vocabulary = Detector([
        DetectionResult("person", 0.95, (1, 1, 39, 39), "YOLO-World"),
        DetectionResult("door", 0.8, (0, 45, 50, 99), "YOLO-World"),
    ])

    results = HybridAccessibilityDetector(fixed, open_vocabulary).detect(image())

    assert [(item.label, item.confidence) for item in results] == [
        ("person", 0.95), ("chair", 0.9), ("door", 0.8)
    ]


def test_hybrid_preserves_fixed_detections_when_open_vocabulary_is_unavailable():
    fixed = Detector([DetectionResult("chair", 0.9, (0, 0, 40, 40), "YOLOX")])

    class Unavailable:
        def detect(self, _):
            raise RuntimeError("missing local model")

    hybrid = HybridAccessibilityDetector(fixed, Unavailable())

    assert [item.label for item in hybrid.detect(image())] == ["chair"]
    assert hybrid.last_open_vocabulary_error == "RuntimeError"
