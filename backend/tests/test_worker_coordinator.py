from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.app.services.worker_coordinator import (
    WorkerCoordinator,
    WorkerCoordinatorError,
)
from backend.tests.test_worker_transport import (
    SESSION_ID,
    start_command,
    worker_factory,
)


@pytest.fixture
def coordinator_setup(worker_factory, tmp_path):
    launched = []

    def launch():
        pipe = worker_factory()
        launched.append(pipe)
        return pipe

    coordinator = WorkerCoordinator(
        launch,
        lock_directory=tmp_path / "claims",
    )
    try:
        yield coordinator, launched
    finally:
        coordinator.shutdown()


def test_repeated_start_launches_once(coordinator_setup):
    coordinator, launched = coordinator_setup
    assert coordinator.start(start_command()).state == "ready"
    assert coordinator.start(start_command()).state == "ready"
    assert len(launched) == 1


def test_concurrent_start_launches_once(coordinator_setup):
    coordinator, launched = coordinator_setup

    with ThreadPoolExecutor(max_workers=6) as pool:
        replies = list(pool.map(
            lambda _: coordinator.start(start_command()),
            range(6),
        ))

    assert all(reply.state == "ready" for reply in replies)
    assert len(launched) == 1


def test_status_before_start_is_unavailable(coordinator_setup):
    coordinator, launched = coordinator_setup
    reply = coordinator.status(SESSION_ID)
    assert reply.state == "unavailable"
    assert reply.cleanup_complete is False
    assert launched == []


def test_stop_is_repeatable_and_blocks_restart(coordinator_setup):
    coordinator, launched = coordinator_setup
    coordinator.start(start_command())

    first = coordinator.stop(SESSION_ID)
    second = coordinator.stop(SESSION_ID)

    assert first.state == second.state == "stopped"
    assert first.cleanup_complete is second.cleanup_complete is True
    assert launched[0].process.poll() is not None

    with pytest.raises(WorkerCoordinatorError):
        coordinator.start(start_command())
    assert len(launched) == 1


def test_unknown_stop_does_not_claim_cleanup(coordinator_setup):
    coordinator, launched = coordinator_setup
    reply = coordinator.stop(SESSION_ID)
    assert reply.state == "unavailable"
    assert reply.cleanup_complete is False

    with pytest.raises(WorkerCoordinatorError):
        coordinator.start(start_command())
    assert launched == []


def test_crashed_child_can_be_replaced(coordinator_setup):
    coordinator, launched = coordinator_setup
    coordinator.start(start_command())
    launched[0].process.kill()
    launched[0].process.wait(timeout=3)

    assert coordinator.start(start_command()).state == "ready"
    assert len(launched) == 2
    assert launched[1].process.poll() is None


def test_crash_observation_is_not_healthy(coordinator_setup):
    coordinator, launched = coordinator_setup
    coordinator.start(start_command())
    launched[0].process.kill()
    launched[0].process.wait(timeout=3)

    reply = coordinator.status(SESSION_ID)
    assert reply.state == "error"
    assert reply.cleanup_complete is False


def test_competing_coordinator_cannot_launch(worker_factory, tmp_path):
    claims = tmp_path / "shared-claims"
    first = WorkerCoordinator(worker_factory, lock_directory=claims)
    second = WorkerCoordinator(worker_factory, lock_directory=claims)

    try:
        first.start(start_command())
        with pytest.raises(WorkerCoordinatorError):
            second.start(start_command())

        assert first.status(SESSION_ID).state == "ready"
    finally:
        second.shutdown()
        first.shutdown()


def test_failed_start_releases_claim(worker_factory, tmp_path):
    claims = tmp_path / "shared-claims"
    failing = WorkerCoordinator(
        lambda: worker_factory("malformed"),
        lock_directory=claims,
    )
    working = WorkerCoordinator(worker_factory, lock_directory=claims)

    try:
        with pytest.raises(WorkerCoordinatorError):
            failing.start(start_command())
        assert working.start(start_command()).state == "ready"
    finally:
        failing.shutdown()
        working.shutdown()


def test_shutdown_stops_child_and_denies_start(coordinator_setup):
    coordinator, launched = coordinator_setup
    coordinator.start(start_command())
    coordinator.shutdown()

    assert launched[0].process.poll() is not None
    with pytest.raises(WorkerCoordinatorError):
        coordinator.start(start_command())
