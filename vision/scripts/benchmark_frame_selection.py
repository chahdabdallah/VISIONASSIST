"""Reproducible 50-candidate labeled benchmark for the frame selector.

This is a local, non-sensitive fixture benchmark.  It is not a substitute for
the physical-phone verification recorded separately in the Task 1 report.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from vision.selection.frame_selector import QualityFrameSelector
from vision.storage.models import FrameCandidate


REPORT = ROOT / "docs" / "testing" / "m2-w2-t1-frame-selection-benchmark.json"


def candidate(image, session_id, when):
    return FrameCandidate(session_id, when, image, image.shape[1], image.shape[0],
                          f"camera_{session_id}", "benchmark-track")


def scene(seed):
    rng = np.random.default_rng(seed)
    image = rng.integers(0, 256, (180, 320, 3), dtype=np.uint8)
    cv2.putText(image, f"SCENE {seed}", (22, 90), cv2.FONT_HERSHEY_SIMPLEX,
                1.2, (255, 255, 255), 3, cv2.LINE_AA)
    return image


def main():
    selector = QualityFrameSelector(refresh_seconds=30)
    session_id, start = uuid4(), datetime.now(timezone.utc)
    samples = []
    for index in range(10):
        sharp = scene(index)
        samples.extend([
            (f"new_scene_{index}", sharp, True),
            (f"duplicate_{index}", sharp.copy(), False),
            (f"dark_{index}", np.zeros_like(sharp), False),
            (f"overexposed_{index}", np.full_like(sharp, 255), False),
            (f"blurred_{index}", cv2.GaussianBlur(sharp, (31, 31), 0), False),
        ])
    decisions = []
    for number, (label, image, expected) in enumerate(samples):
        result = selector.evaluate(candidate(image, session_id, start + timedelta(seconds=number)))
        decisions.append({"label": label, "expected_selected": expected,
                          "selected": result.selected is not None,
                          "reason": result.rejection_reason,
                          "evaluation_ms": round(result.evaluation_ms, 3)})
    true_positive = sum(item["selected"] and item["expected_selected"] for item in decisions)
    false_positive = sum(item["selected"] and not item["expected_selected"] for item in decisions)
    false_negative = sum(not item["selected"] and item["expected_selected"] for item in decisions)
    precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0
    recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0
    REPORT.write_text(json.dumps({
        "candidate_count": len(decisions), "precision": precision, "recall": recall,
        "retention_rate": sum(item["selected"] for item in decisions) / len(decisions),
        "metrics": selector.metrics().__dict__, "decisions": decisions,
    }, indent=2, default=str), encoding="utf-8")
    print(f"wrote {REPORT}")
    print(f"precision={precision:.3f} recall={recall:.3f} retained={sum(d['selected'] for d in decisions)}/{len(decisions)}")


if __name__ == "__main__":
    main()
