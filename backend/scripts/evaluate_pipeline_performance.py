"""M3-W4-T3 real pipeline latency and resource reporting."""

import argparse
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "m3_w4_t3"
CSV_PATH = ROOT / "latency_measurements_v1.csv"

STAGES = (
    "upload_ms",
    "stt_ms",
    "retrieval_ms",
    "vlm_ms",
    "tts_ms",
    "playback_ms",
    "queue_ms",
)

FIELDS = (
    "run_id", "case_id", "split", "language",
    "hardware_id", "measurement_source",
    "real_components_verified", "status",
    *STAGES,
    "total_response_ms",
    "peak_cpu_percent",
    "peak_ram_mib",
    "peak_system_ram_mib",
    "queue_depth",
    "playback_completed",
    "failure_reason",
    "notes",
)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def percentile(values, percentage):
    """Nearest-rank percentile for observed samples."""
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(len(ordered) * percentage / 100) - 1)
    return ordered[index]


def evaluate(rows):
    seen = set()
    groups = {}
    failures = []

    for row in rows:
        run_id = row["run_id"].strip()
        if not run_id:
            if any(value.strip() for value in row.values() if value):
                raise ValueError("Partially populated run without run_id")
            continue

        if run_id in seen:
            raise ValueError(f"Duplicate run_id: {run_id}")
        seen.add(run_id)

        status = row["status"].strip()
        if status not in {"completed", "failed", "pending"}:
            raise ValueError(f"{run_id}: invalid status")

        if status == "pending":
            continue

        if row["language"] not in {"en", "fr"}:
            raise ValueError(f"{run_id}: invalid language")
        if row["split"] not in {"tuning", "held_out"}:
            raise ValueError(f"{run_id}: invalid split")
        if not row["hardware_id"].strip():
            raise ValueError(f"{run_id}: missing hardware")
        if not row["measurement_source"].strip():
            raise ValueError(f"{run_id}: missing measurement source")
        if not row["case_id"].strip():
            raise ValueError(f"{run_id}: missing case ID")
        if row["real_components_verified"] not in {"yes", "no"}:
            raise ValueError(f"{run_id}: missing real integration status")

        for field in (*STAGES, "total_response_ms",
                      "peak_cpu_percent", "peak_ram_mib",
                      "peak_system_ram_mib", "queue_depth"):
            raw = row[field].strip()
            if raw:
                value = float(raw)
                if not math.isfinite(value) or value < 0:
                    raise ValueError(f"{run_id}: invalid {field}")
                if field == "peak_cpu_percent" and value > 100:
                    raise ValueError(f"{run_id}: invalid CPU percentage")

        if status == "failed":
            if not row["failure_reason"].strip():
                raise ValueError(f"{run_id}: missing failure reason")
            failures.append({
                "run_id": run_id,
                "case_id": row["case_id"],
                "reason": row["failure_reason"],
            })
            continue

        if row["playback_completed"] not in {"yes", "no"}:
            raise ValueError(f"{run_id}: playback outcome missing")

        if not row["total_response_ms"].strip():
            raise ValueError(f"{run_id}: total response time missing")

        key = (
            row["split"],
            row["language"],
            row["hardware_id"],
            row["real_components_verified"],
        )
        groups.setdefault(key, []).append(row)

    report = {}

    for key, samples in sorted(groups.items()):
        split, language, hardware, real = key
        totals = [float(r["total_response_ms"]) for r in samples]

        def summarize(field):
            values = [
                float(r[field])
                for r in samples if r[field].strip()
            ]
            return {
                "measured": len(values),
                "median": percentile(values, 50),
                "p95": percentile(values, 95),
                "max": max(values) if values else None,
            }

        report["|".join(key)] = {
            "split": split,
            "language": language,
            "hardware": hardware,
            "real_components_verified": real,
            "completed_runs": len(samples),
            "total_response_ms": summarize("total_response_ms"),
            "stages_ms": {
                stage: summarize(stage) for stage in STAGES
            },
            "peak_cpu_percent": summarize("peak_cpu_percent"),
            "peak_ram_mib": summarize("peak_ram_mib"),
            "peak_system_ram_mib": summarize("peak_system_ram_mib"),
            "playback_completed": sum(
                r["playback_completed"] == "yes" for r in samples
            ),
        }

    return {
        "method": "nearest-rank percentiles; no synthetic timings",
        "completed_runs": sum(
            group["completed_runs"] for group in report.values()
        ),
        "failed_runs": len(failures),
        "groups": report,
        "failures": failures,
    }


def initialize():
    if CSV_PATH.exists():
        raise SystemExit("Latency table exists; refusing to overwrite.")

    ROOT.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", encoding="utf-8", newline="") as file:
        csv.DictWriter(file, fieldnames=FIELDS).writeheader()
    print(f"Created empty measurement table: {CSV_PATH}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()

    if args.init:
        initialize()
    elif args.report:
        print(json.dumps(
            evaluate(read_csv(CSV_PATH)),
            indent=2,
            ensure_ascii=False,
        ))
    else:
        parser.error("Use --init or --report")


if __name__ == "__main__":
    main()
