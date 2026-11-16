import pytest

from backend.app.ai.pipeline_monitor import PipelineMonitor


def test_three_consecutive_failures_degrade_worker():
    monitor = PipelineMonitor(failure_threshold=3)

    monitor.record_failure()
    monitor.record_failure()

    assert monitor.status == "ready"

    monitor.record_failure()

    assert monitor.status == "unavailable"
    assert monitor.failed_iterations == 3


def test_success_recovers_health():
    monitor = PipelineMonitor(failure_threshold=2)

    monitor.record_failure()
    monitor.record_failure()

    assert monitor.status == "unavailable"

    monitor.record_success(worked=True)

    assert monitor.status == "ready"
    assert monitor.completed_iterations == 1
    assert monitor.consecutive_failures == 0


def test_idle_iteration_is_successful_poll():
    monitor = PipelineMonitor(failure_threshold=1)

    monitor.record_failure()
    monitor.record_success(worked=False)

    assert monitor.status == "ready"
    assert monitor.idle_iterations == 1


def test_snapshot_contains_no_private_payloads():
    monitor = PipelineMonitor()
    snapshot = monitor.snapshot()

    assert set(snapshot) == {
        "status",
        "completed_iterations",
        "idle_iterations",
        "failed_iterations",
        "consecutive_failures",
    }


def test_invalid_threshold_rejected():
    with pytest.raises(ValueError):
        PipelineMonitor(failure_threshold=0)
