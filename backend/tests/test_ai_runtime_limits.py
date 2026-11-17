import asyncio

import pytest

from backend.app.ai.runtime_limits import (
    BoundedStageRunner,
    StageError,
    StagePolicy,
)


def test_success():
    async def scenario():
        runner = BoundedStageRunner()

        async def work():
            return "completed"

        return await runner.run("vlm", work, StagePolicy(1.0))

    assert asyncio.run(scenario()) == "completed"


def test_timeout():
    async def scenario():
        runner = BoundedStageRunner()

        async def slow():
            await asyncio.sleep(1)

        await runner.run("stt", slow, StagePolicy(0.01))

    with pytest.raises(StageError, match="stt: timeout"):
        asyncio.run(scenario())


def test_timeout_retry_is_capped():
    attempts = 0

    async def scenario():
        runner = BoundedStageRunner()

        async def slow():
            nonlocal attempts
            attempts += 1
            await asyncio.sleep(1)

        await runner.run(
            "retrieval",
            slow,
            StagePolicy(0.01, retries=2, backoff_seconds=0),
        )

    with pytest.raises(StageError, match="retrieval: timeout"):
        asyncio.run(scenario())

    assert attempts == 3


def test_overload_rejected():
    async def scenario():
        runner = BoundedStageRunner(max_parallel=1, max_pending=1)
        entered = asyncio.Event()
        release = asyncio.Event()

        async def blocking():
            entered.set()
            await release.wait()

        first = asyncio.create_task(
            runner.run("vlm", blocking, StagePolicy(2.0))
        )

        try:
            await entered.wait()

            with pytest.raises(StageError, match="overloaded"):
                await runner.run(
                    "vlm",
                    blocking,
                    StagePolicy(2.0),
                )
        finally:
            release.set()
            await first

        assert runner.pending == 0

    asyncio.run(scenario())


def test_errors_hide_exception_details():
    async def scenario():
        runner = BoundedStageRunner()

        async def failing():
            raise RuntimeError("PRIVATE_SECRET_INFORMATION")

        await runner.run("tts", failing, StagePolicy(1.0))

    with pytest.raises(StageError) as error:
        asyncio.run(scenario())

    assert error.value.code == "execution_failed"
    assert "PRIVATE_SECRET_INFORMATION" not in str(error.value)


def test_metric_records_outcome():
    metrics = []

    async def scenario():
        runner = BoundedStageRunner(
            on_metric=lambda stage, status, elapsed: metrics.append(
                (stage, status, elapsed)
            )
        )

        async def work():
            return 123

        return await runner.run("tts", work, StagePolicy(1.0))

    assert asyncio.run(scenario()) == 123
    assert metrics[0][0] == "tts"
    assert metrics[0][1] == "completed"
    assert metrics[0][2] >= 0
