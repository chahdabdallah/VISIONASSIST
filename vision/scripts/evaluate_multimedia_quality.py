"""Score a labeled JSONL evaluation set without mutating project data.

Each row may contain selection, OCR, detection, retrieval, and embedding
observations. See docs/testing/m2-w4-evaluation-format.json for the schema.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path


def _edit_distance(left: str, right: str) -> int:
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def _rates(values):
    values = sorted(values)
    if not values:
        return {"count": 0, "median_ms": None, "p95_ms": None}
    return {"count": len(values), "median_ms": statistics.median(values),
            "p95_ms": values[max(0, math.ceil(.95 * len(values)) - 1)]}


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union else 0.0


def _map50(samples):
    labels = sorted({box["label"] for sample in samples
                     for box in sample["detection"].get("expected_boxes", [])})
    class_aps = {}
    for label in labels:
        truths = {sample.get("sample_id", str(i)): [b["box"] for b in sample["detection"].get("expected_boxes", [])
                                        if b["label"] == label]
                  for i, sample in enumerate(samples)}
        total = sum(map(len, truths.values()))
        predictions = sorted(
            [(float(box.get("confidence", 1.0)), sample.get("sample_id", str(i)), box["box"])
             for i, sample in enumerate(samples) for box in sample["detection"].get("actual_boxes", [])
             if box["label"] == label], reverse=True)
        matched = {sample_id: set() for sample_id in truths}
        points = []
        tp = fp = 0
        for _, sample_id, box in predictions:
            candidates = truths.get(sample_id, [])
            choices = [(index, _iou(box, truth)) for index, truth in enumerate(candidates)
                       if index not in matched.get(sample_id, set())]
            best_index, best_iou = max(choices, key=lambda x: x[1], default=(-1, 0.0))
            if best_iou >= .5:
                tp += 1; matched.setdefault(sample_id, set()).add(best_index)
            else:
                fp += 1
            points.append((tp / max(1, tp + fp), tp / total if total else 0.0))
        # 101-point interpolated AP at IoU 0.50.
        class_aps[label] = sum(max((p for p, r in points if r >= threshold), default=0.0)
                               for threshold in (i / 100 for i in range(101))) / 101
    return {"map50": sum(class_aps.values()) / len(class_aps) if class_aps else None,
            "per_class_ap50": class_aps, "classes_with_ground_truth": len(labels)}


def evaluate(rows, *, include_conditions=True):
    output = {"samples": len(rows), "selection": {}, "ocr": {},
              "detection": {}, "retrieval": {}, "embedding": {},
              "by_condition": {}}
    selection = [r["selection"] for r in rows if "selection" in r]
    if selection:
        tp = sum(s["selected"] and s["should_select"] for s in selection)
        fp = sum(s["selected"] and not s["should_select"] for s in selection)
        fn = sum(not s["selected"] and s["should_select"] for s in selection)
        output["selection"] = {
            "precision": tp / (tp + fp) if tp + fp else 0.0,
            "recall": tp / (tp + fn) if tp + fn else 0.0,
            "duplicate_rate": sum(bool(s.get("duplicate")) for s in selection) / len(selection),
            "important_misses": sum(bool(s.get("important")) and not s["selected"] for s in selection),
            "latency": _rates([float(s["evaluation_ms"]) for s in selection if s.get("evaluation_ms") is not None]),
            "samples": len(selection),
        }
    ocr = [r["ocr"] for r in rows if "ocr" in r]
    if ocr:
        chars = words = exact = total_chars = total_words = 0
        latencies = []
        for sample in ocr:
            expected, actual = sample["expected"], sample["actual"]
            chars += _edit_distance(expected, actual)
            total_chars += len(expected)
            ew, aw = expected.split(), actual.split()
            words += _edit_distance(ew, aw)
            total_words += len(ew)
            exact += expected == actual
            if sample.get("latency_ms") is not None:
                latencies.append(float(sample["latency_ms"]))
        output["ocr"] = {"cer": chars / total_chars if total_chars else 0.0,
                          "wer": words / total_words if total_words else 0.0,
                          "exact_match_rate": exact / len(ocr), "latency": _rates(latencies),
                          "samples": len(ocr)}
    detections = [r["detection"] for r in rows if "detection" in r]
    if detections:
        tp = fp = fn = 0
        for sample in detections:
            expected, actual = set(sample["expected_labels"]), set(sample["actual_labels"])
            tp += len(expected & actual); fp += len(actual - expected); fn += len(expected - actual)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        output["detection"] = {"micro_precision": precision, "micro_recall": recall,
                               "micro_f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
                               "tp": tp, "fp": fp, "fn": fn, "samples": len(detections),
                               "latency": _rates([float(s["latency_ms"]) for s in detections if s.get("latency_ms") is not None]),
                               "note": "Label-level micro metrics; localization mAP requires bounding-box annotations."}
        if any("expected_boxes" in sample for sample in detections):
            output["detection"].update(_map50([r for r in rows if "detection" in r]))
    retrieval = [r["retrieval"] for r in rows if "retrieval" in r]
    if retrieval:
        p_at_k = recall_at_k = reciprocal_rank = empty_correct = 0.0
        for sample in retrieval:
            expected, actual = set(sample["relevant_ids"]), list(sample["returned_ids"])
            k = max(1, int(sample.get("k", len(actual) or 1)))
            hits = [item for item in actual[:k] if item in expected]
            p_at_k += len(hits) / k
            recall_at_k += len(hits) / len(expected) if expected else float(not actual)
            reciprocal_rank += next((1 / i for i, item in enumerate(actual, 1) if item in expected), 0.0)
            if not expected:
                empty_correct += float(not actual)
        n = len(retrieval)
        output["retrieval"] = {"precision_at_k": p_at_k / n, "recall_at_k": recall_at_k / n,
                                "mrr": reciprocal_rank / n,
                                "empty_query_accuracy": empty_correct / n, "samples": n,
                                "latency": _rates([float(s["latency_ms"]) for s in retrieval if s.get("latency_ms") is not None])}
    embeddings = [r["embedding"] for r in rows if "embedding" in r]
    if embeddings:
        valid = 0
        for sample in embeddings:
            vector = sample.get("vector", [])
            if (vector and all(math.isfinite(float(v)) for v in vector)
                    and (sample.get("expected_dim") is None or len(vector) == sample["expected_dim"])):
                valid += 1
        output["embedding"] = {"finite_nonempty_rate": valid / len(embeddings),
                               "dimensions": sorted({len(s.get("vector", [])) for s in embeddings}),
                               "latency": _rates([float(s["latency_ms"]) for s in embeddings if s.get("latency_ms") is not None]),
                               "samples": len(embeddings)}
    similarities = [r["similarity_pair"] for r in rows if "similarity_pair" in r]
    if similarities:
        output["embedding"]["similarity_pairs"] = len(similarities)
        output["embedding"]["mean_absolute_similarity_error"] = statistics.mean(
            abs(float(item["actual"]) - float(item["expected"])) for item in similarities
        )
    grouped = defaultdict(list)
    for row in rows:
        condition = row.get("condition")
        if condition:
            grouped[str(condition)].append(row)
    if include_conditions:
        output["by_condition"] = {
            name: evaluate(items, include_conditions=False)
            for name, items in sorted(grouped.items())
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="UTF-8 JSONL with labels and measured predictions")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    report = json.dumps(evaluate(rows), indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
