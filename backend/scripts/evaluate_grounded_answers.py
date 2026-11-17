"""Manual, evidence-based answer scoring for M3-W4-T3."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "m3_w4_t3"

FIELDS = [
    "case_id", "answer_text", "evidence_checked",
    "pixel_verified", "label", "hallucinated_claim",
    "uncertainty_appropriate", "historical_correct",
    "reviewer", "independent_reviewer", "notes",
]

LABELS = {
    "supported_fact", "incomplete_answer",
    "hallucinated_fact", "inappropriate_certainty",
    "correct_abstention",
}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def initialize():
    cases = read_csv(ROOT / "evaluation_cases_v1.csv")
    destination = ROOT / "answer_scoring_v1.csv"

    if destination.exists():
        raise SystemExit("Scoring file already exists; refusing to overwrite it.")

    write_csv(destination, [
        {**dict.fromkeys(FIELDS, ""), "case_id": c["case_id"]}
        for c in cases
    ])
    print(f"Created {destination} with {len(cases)} unscored cases")


def evaluate(cases, scores):
    case_map = {case["case_id"]: case for case in cases}
    if len(case_map) != len(cases):
        raise ValueError("Duplicate dataset case ID")

    reviewed = []
    seen = set()

    for score in scores:
        case_id = score["case_id"]

        if case_id not in case_map or case_id in seen:
            raise ValueError(f"Unknown or duplicate scoring ID: {case_id}")
        seen.add(case_id)

        if not score["label"]:
            if any(score.get(field, "").strip() for field in
                   FIELDS if field not in {"case_id", "notes"}):
                raise ValueError(f"Partially scored case: {case_id}")
            continue

        case = case_map[case_id]
        label = score["label"]

        if label not in LABELS:
            raise ValueError(f"Invalid label: {case_id}")

        for field in (
            "question_text", "allowed_answer",
            "label_source", "media_permission"
        ):
            if not case[field].strip():
                raise ValueError(f"{case_id}: missing {field}")

        for field in ("answer_text", "reviewer"):
            if not score[field].strip():
                raise ValueError(f"{case_id}: missing {field}")

        if score["evidence_checked"] != "yes":
            raise ValueError(f"{case_id}: evidence not checked")

        if score["pixel_verified"] not in {"yes", "not_applicable"}:
            raise ValueError(f"{case_id}: pixel verification missing")

        if (
            case["frame_reference"].strip()
            and score["pixel_verified"] != "yes"
        ):
            raise ValueError(f"{case_id}: frame pixels not verified")

        for field in ("hallucinated_claim", "uncertainty_appropriate"):
            if score[field] not in {"yes", "no"}:
                raise ValueError(f"{case_id}: missing {field}")

        if label == "hallucinated_fact" and score["hallucinated_claim"] != "yes":
            raise ValueError(f"{case_id}: inconsistent hallucination label")

        if label in {"supported_fact", "correct_abstention"}:
            if score["hallucinated_claim"] != "no":
                raise ValueError(f"{case_id}: unsupported success label")

        if label == "correct_abstention":
            if score["uncertainty_appropriate"] != "yes":
                raise ValueError(f"{case_id}: abstention not appropriate")

        if label == "inappropriate_certainty":
            if score["uncertainty_appropriate"] != "no":
                raise ValueError(f"{case_id}: certainty label inconsistent")

        if case["temporal_intent"] == "historical":
            if score["historical_correct"] not in {"yes", "no"}:
                raise ValueError(f"{case_id}: historical correctness missing")
        elif score["historical_correct"]:
            raise ValueError(f"{case_id}: unexpected historical score")

        if case["scenario"] == "ambiguous_question":
            second = score["independent_reviewer"].strip()
            if not second or second == score["reviewer"].strip():
                raise ValueError(f"{case_id}: independent reviewer required")

        reviewed.append((case, score))

    def metrics(items):
        count = len(items)
        if not count:
            return {"reviewed": 0, "metrics": None}

        good = sum(
            s["label"] in {"supported_fact", "correct_abstention"}
            for _, s in items
        )
        hallucinated = sum(
            s["hallucinated_claim"] == "yes" for _, s in items
        )
        appropriate = sum(
            s["uncertainty_appropriate"] == "yes" for _, s in items
        )
        history = [
            s for c, s in items if c["temporal_intent"] == "historical"
        ]

        return {
            "reviewed": count,
            "label_counts": dict(Counter(s["label"] for _, s in items)),
            "grounded_correct": good,
            "grounded_accuracy": good / count,
            "hallucination_cases": hallucinated,
            "hallucination_rate": hallucinated / count,
            "appropriate_uncertainty_cases": appropriate,
            "uncertainty_appropriateness": appropriate / count,
            "historical_reviewed": len(history),
            "historical_correct": sum(
                s["historical_correct"] == "yes" for s in history
            ),
            "historical_accuracy": (
                sum(s["historical_correct"] == "yes" for s in history)
                / len(history) if history else None
            ),
        }

    held_out = [
        (c, s) for c, s in reviewed if c["split"] == "held_out"
    ]

    return {
        "registered_cases": len(cases),
        "reviewed_cases": len(reviewed),
        "pending_cases": len(cases) - len(reviewed),
        "tuning": metrics([
            (c, s) for c, s in reviewed if c["split"] == "tuning"
        ]),
        "held_out": metrics(held_out),
        "held_out_by_language": {
            lang: metrics([
                (c, s) for c, s in held_out if c["language"] == lang
            ])
            for lang in ("en", "fr")
        },
        "held_out_by_temporal_intent": {
            intent: metrics([
                (c, s) for c, s in held_out
                if c["temporal_intent"] == intent
            ])
            for intent in ("current", "historical", "ambiguous", "safety")
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()

    if args.init:
        initialize()
    elif args.report:
        results = evaluate(
            read_csv(ROOT / "evaluation_cases_v1.csv"),
            read_csv(ROOT / "answer_scoring_v1.csv"),
        )
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        parser.error("Use --init or --report")


if __name__ == "__main__":
    main()
