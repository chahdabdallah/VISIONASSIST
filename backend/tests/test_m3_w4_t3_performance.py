import pytest

from backend.scripts.evaluate_pipeline_performance import (
    evaluate,
    percentile,
)


def sample():
    return {
        "run_id": "run-001",
        "case_id": "T52-EN-01",
        "split": "held_out",
        "language": "en",
        "hardware_id": "test-machine",
        "measurement_source": "automated test fixture",
        "real_components_verified": "no",
        "status": "completed",
        "upload_ms": "100",
        "stt_ms": "200",
        "retrieval_ms": "50",
        "vlm_ms": "300",
        "tts_ms": "100",
        "playback_ms": "100",
        "queue_ms": "0",
        "total_response_ms": "900",
        "peak_cpu_percent": "60",
        "peak_ram_mib": "1024",
        "peak_system_ram_mib": "2048",
        "queue_depth": "0",
        "playback_completed": "yes",
        "failure_reason": "",
        "notes": "",
    }


def test_empty_report_has_no_invented_results():
    result = evaluate([])
    assert result["completed_runs"] == 0
    assert result["groups"] == {}


def test_completed_sample():
    result = evaluate([sample()])
    assert result["completed_runs"] == 1
    group = next(iter(result["groups"].values()))
    assert group["total_response_ms"]["median"] == 900


def test_nearest_rank_percentiles():
    assert percentile([100, 200, 300, 400, 500], 50) == 300
    assert percentile([100, 200, 300, 400, 500], 95) == 500


def test_missing_total_rejected():
    row = sample()
    row["total_response_ms"] = ""
    with pytest.raises(ValueError):
        evaluate([row])


def test_duplicate_run_rejected():
    row = sample()
    with pytest.raises(ValueError):
        evaluate([row, row])


def test_negative_latency_rejected():
    row = sample()
    row["vlm_ms"] = "-10"
    with pytest.raises(ValueError):
        evaluate([row])


def test_failed_run_remains_visible():
    row = sample()
    row["status"] = "failed"
    row["failure_reason"] = "VLM timeout"
    result = evaluate([row])
    assert result["failed_runs"] == 1
    assert result["completed_runs"] == 0


def test_real_and_mock_measurements_separate():
    real = sample()
    real["run_id"] = "run-real"
    real["real_components_verified"] = "yes"
    result = evaluate([sample(), real])
    assert len(result["groups"]) == 2


def test_english_french_separate():
    french = sample()
    french["run_id"] = "run-fr"
    french["language"] = "fr"
    result = evaluate([sample(), french])
    assert len(result["groups"]) == 2


def test_pending_is_not_measured():
    row = sample()
    row["status"] = "pending"
    result = evaluate([row])
    assert result["completed_runs"] == 0
