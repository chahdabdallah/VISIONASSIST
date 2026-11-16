import csv
import json
from pathlib import Path

ROOT = (
    Path(__file__).resolve().parents[1]
    / "evaluation"
    / "m3_w4_t3"
)

def read_cases():
    with (ROOT / "evaluation_cases_v1.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        return list(csv.DictReader(file))


def test_case_count_and_unique_ids():
    rows = read_cases()
    assert len(rows) == 24
    assert len({row["case_id"] for row in rows}) == 24


def test_language_balance():
    rows = read_cases()
    assert sum(r["language"] == "en" for r in rows) == 12
    assert sum(r["language"] == "fr" for r in rows) == 12


def test_separate_evaluation_splits():
    rows = read_cases()
    assert sum(r["split"] == "tuning" for r in rows) == 6
    assert sum(r["split"] == "held_out" for r in rows) == 18


def test_all_required_scenarios():
    rows = read_cases()
    scenarios = {r["scenario"] for r in rows}
    assert scenarios == {
        "live_object",
        "multiple_objects",
        "english_sign",
        "french_sign",
        "historical_passed_sign",
        "low_quality_frame",
        "stale_camera",
        "no_relevant_evidence",
        "unsupported_object",
        "ambiguous_question",
        "unsupported_safety_question",
        "mixed_language_evidence",
    }


def test_no_unverified_ground_truth_or_results():
    rows = read_cases()
    for row in rows:
        if row["case_status"] == "pending_media_and_labels":
            assert not row["allowed_answer"]
            assert not row["evidence_ids"]
            assert not row["label_source"]
            assert not row["independent_reviewer"]


def test_dataset_metadata():
    metadata = json.loads(
        (ROOT / "dataset_metadata.json").read_text(
            encoding="utf-8"
        )
    )
    assert metadata["case_count"] == 24
    assert metadata["results"] is None
    assert metadata["evaluation_status"] == "not_started"
