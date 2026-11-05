from pathlib import Path

import numpy as np
import pytest

from vision.detection.object_detector import YOLOXObjectDetector


def image():
    return np.zeros((100, 200, 3), dtype=np.uint8)


def test_predictor_results_are_filtered_clipped_and_labeled():
    detector = YOLOXObjectDetector(
        checkpoint="unused.pth",
        confidence=0.5,
        predictor=lambda _: [
            ((-10, 5, 210, 90), 0.9, 0),
            ((1, 1, 10, 10), 0.4, 2),
            ((5, 5, 5, 20), 0.9, 2),
            ((5, 5, 20, 20), 0.9, 99),
        ],
    )

    detections = detector.detect(image())

    assert len(detections) == 1
    assert detections[0].label == "person"
    assert detections[0].confidence == 0.9
    assert detections[0].bounding_box == (0.0, 5.0, 200.0, 90.0)
    assert detections[0].model_name == "YOLOX-Nano COCO"
    assert detector.last_duration_ms is not None


def test_invalid_images_are_rejected_before_prediction():
    detector = YOLOXObjectDetector(
        checkpoint="unused.pth", predictor=lambda _: []
    )

    with pytest.raises(ValueError, match="3 color channels"):
        detector.detect(np.zeros((2, 2), dtype=np.uint8))


def test_missing_checkpoint_has_clear_error():
    path = Path("does-not-exist-yolox-nano.pth")
    detector = YOLOXObjectDetector(checkpoint=path)

    with pytest.raises(RuntimeError, match="YOLOX checkpoint is missing"):
        detector.detect(image())


def test_confidence_must_be_a_probability():
    with pytest.raises(ValueError, match="between zero and one"):
        YOLOXObjectDetector(checkpoint="unused.pth", confidence=1.1)
