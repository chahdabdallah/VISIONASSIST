"""WER/CER evaluation with verified EN/FR reference transcripts."""

import argparse
import csv
import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "m3_w4_t3"

FIELDS = [
    "case_id", "split", "language", "audio_reference",
    "reference_text", "hypothesis_text",
    "reference_verified", "recording_permission",
]


def normalize(text):
    text = unicodedata.normalize("NFC", text).casefold()
    return " ".join(
        "".join(
            char if char.isalnum() or char.isspace() else " "
            for char in text
        ).split()
    )


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + (left != right),
            ))
        previous = current
    return previous[-1]


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def initialize():
    destination = ROOT / "speech_scoring_v1.csv"
    if destination.exists():
        raise SystemExit("Speech scoring file exists; not overwriting.")

    cases = read_csv(ROOT / "evaluation_cases_v1.csv")
    with destination.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        for case in cases:
            writer.writerow({
                **dict.fromkeys(FIELDS, ""),
                "case_id": case["case_id"],
                "split": case["split"],
                "language": case["language"],
            })

    print(f"Created {len(cases)} unscored speech case slots")


def evaluate(rows, cases=None):
    case_map = (
        {case["case_id"]: case for case in cases}
        if cases is not None else None
    )
    seen = set()
    groups = {}

    for row in rows:
        case_id = row["case_id"]

        if case_id in seen:
            raise ValueError(f"Duplicate case: {case_id}")
        seen.add(case_id)

        if case_map is not None:
            case = case_map.get(case_id)
            if case is None:
                raise ValueError(f"Unknown case: {case_id}")
            if (
                row["language"] != case["language"]
                or row["split"] != case["split"]
            ):
                raise ValueError(f"Dataset mismatch: {case_id}")

        if row["language"] not in {"en", "fr"}:
            raise ValueError(f"Unsupported language: {case_id}")
        if row["split"] not in {"tuning", "held_out"}:
            raise ValueError(f"Invalid split: {case_id}")

        ref = row["reference_text"].strip()
        hyp = row["hypothesis_text"].strip()

        if not ref and not hyp:
            continue

        if (
            not ref
            or row["reference_verified"] != "yes"
            or not row["audio_reference"].strip()
            or not row["recording_permission"].strip()
        ):
            raise ValueError(f"Unverified speech case: {case_id}")

        reference = normalize(ref)
        hypothesis = normalize(hyp)
        reference_words = reference.split()
        hypothesis_words = hypothesis.split()

        if not reference_words:
            raise ValueError(f"Empty normalized reference: {case_id}")

        word_errors = edit_distance(reference_words, hypothesis_words)
        char_errors = edit_distance(reference, hypothesis)

        key = (row["split"], row["language"])
        group = groups.setdefault(key, {
            "count": 0,
            "word_errors": 0,
            "reference_words": 0,
            "character_errors": 0,
            "reference_characters": 0,
        })

        group["count"] += 1
        group["word_errors"] += word_errors
        group["reference_words"] += len(reference_words)
        group["character_errors"] += char_errors
        group["reference_characters"] += len(reference)

    result = {}

    for split in ("tuning", "held_out"):
        result[split] = {}
        for language in ("en", "fr"):
            group = groups.get((split, language))
            if group is None:
                result[split][language] = {
                    "recordings": 0,
                    "wer": None,
                    "cer": None,
                }
            else:
                result[split][language] = {
                    **group,
                    "recordings": group["count"],
                    "wer": (
                        group["word_errors"] / group["reference_words"]
                    ),
                    "cer": (
                        group["character_errors"]
                        / group["reference_characters"]
                    ),
                }

    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()

    if args.init:
        initialize()
    elif args.report:
        result = evaluate(
            read_csv(ROOT / "speech_scoring_v1.csv"),
            read_csv(ROOT / "evaluation_cases_v1.csv"),
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        parser.error("Use --init or --report")


if __name__ == "__main__":
    main()
