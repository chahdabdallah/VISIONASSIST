from vision.scripts.evaluate_multimedia_quality import evaluate


def test_evaluator_reports_ocr_selection_detection_retrieval_and_conditions():
    rows = [{
        "condition": "fr_dim",
        "selection": {"selected": True, "should_select": True, "important": True},
        "ocr": {"expected": "ENTRÉE", "actual": "ENTREE", "latency_ms": 12},
        "detection": {
            "expected_labels": ["door", "sign"], "actual_labels": ["door"],
            "expected_boxes": [{"label": "door", "box": [0, 0, 10, 10]}],
            "actual_boxes": [{"label": "door", "box": [0, 0, 10, 10], "confidence": 0.9}],
        },
        "retrieval": {"relevant_ids": ["f1"], "returned_ids": ["f1"], "k": 1},
        "embedding": {"vector": [0.2, 0.3], "latency_ms": 5},
    }]
    result = evaluate(rows)
    assert result["selection"]["recall"] == 1
    assert result["ocr"]["exact_match_rate"] == 0
    assert result["detection"]["micro_recall"] == 0.5
    assert result["detection"]["map50"] == 1
    assert result["retrieval"]["mrr"] == 1
    assert result["embedding"]["finite_nonempty_rate"] == 1
    assert result["by_condition"]["fr_dim"]["ocr"]["samples"] == 1
