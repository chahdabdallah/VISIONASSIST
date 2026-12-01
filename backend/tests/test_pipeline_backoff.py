from backend.app.ai.pipeline_monitor import PipelineMonitor


def test_retry_backoff_is_bounded():
    monitor = PipelineMonitor()

    assert monitor.next_poll_delay() == 0.5

    delays = []
    for _ in range(10):
        monitor.record_failure()
        delays.append(monitor.next_poll_delay())

    assert delays[0] == 0.25
    assert delays[1] == 0.5
    assert delays[2] == 1.0
    assert max(delays) == 4.0
    assert delays == sorted(delays)


def test_backoff_resets_after_success():
    monitor = PipelineMonitor()

    for _ in range(5):
        monitor.record_failure()

    assert monitor.next_poll_delay() > 0.5

    monitor.record_success(worked=True)

    assert monitor.next_poll_delay() == 0.5
    assert monitor.consecutive_failures == 0
