"""YOLO11 + YOLOE consensus: only reliable labels are reported."""
import numpy as np

from vision.detection.ultralytics_detector import ConsensusDetector, UltralyticsDetector

IMAGE = np.zeros((1280, 720, 3), dtype=np.uint8)
COCO = frozenset({"person", "cup", "chair", "horse", "bed", "dining table", "toilet", "vase"})


def detector(raw, name):
    return UltralyticsDetector(checkpoint="unused", name=name, predictor=lambda image: raw)


def consensus(first, second):
    return ConsensusDetector(detector(first, "yolo11s"), detector(second, "yoloe"),
                             primary_labels=COCO)


def labels(results):
    return sorted((item.label, round(item.confidence, 2)) for item in results)


def test_agreeing_models_report_the_object():
    box = (200, 400, 500, 800)
    result = consensus([(box, 0.6, "cup")], [((210, 410, 505, 790), 0.55, "mug")]).detect(IMAGE)
    assert labels(result) == [("cup", 0.6)]


def test_single_model_mid_confidence_coco_label_is_dropped():
    """yolo11s saw a "horse" in a close-up of a painting; YOLOE did not."""
    result = consensus([((50, 50, 600, 1200), 0.67, "horse")], []).detect(IMAGE)
    assert result == []


def test_very_confident_single_model_label_is_kept():
    result = consensus([((50, 50, 300, 300), 0.95, "cup")], []).detect(IMAGE)
    assert labels(result) == [("cup", 0.95)]


def test_open_vocabulary_only_labels_need_moderate_confidence():
    result = consensus([], [((0, 0, 700, 600), 0.79, "framed painting"),
                            ((0, 0, 700, 1200), 0.4, "window")]).detect(IMAGE)
    assert labels(result) == [("painting", 0.79)]


def test_people_are_always_kept_for_privacy_redaction():
    result = consensus([((100, 100, 200, 400), 0.4, "person")], []).detect(IMAGE)
    assert labels(result) == [("person", 0.4)]


def test_secondary_coco_label_without_agreement_needs_high_confidence():
    result = consensus([], [((0, 0, 100, 100), 0.6, "toilet")]).detect(IMAGE)
    assert result == []
