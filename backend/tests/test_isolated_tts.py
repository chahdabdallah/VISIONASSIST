import asyncio
import time

import pytest

from backend.app.ai.isolated_tts import synthesize_isolated


def successful_worker(connection, model_directory, segments):
    try:
        connection.send_bytes(b"\x01" + b"test-audio")
    finally:
        connection.close()


def failed_worker(connection, model_directory, segments):
    try:
        connection.send_bytes(b"\x00")
    finally:
        connection.close()


def hanging_worker(connection, model_directory, segments):
    try:
        time.sleep(30)
    finally:
        connection.close()


def test_isolated_process_returns_result():
    async def scenario():
        return await synthesize_isolated(
            ".",
            [("Hello", "en")],
            timeout_seconds=10,
            _worker=successful_worker,
        )

    assert asyncio.run(scenario()) == b"test-audio"


def test_isolated_process_reports_failure():
    async def scenario():
        await synthesize_isolated(
            ".",
            [("Hello", "en")],
            timeout_seconds=10,
            _worker=failed_worker,
        )

    with pytest.raises(RuntimeError, match="ANSWER_AUDIO_UNAVAILABLE"):
        asyncio.run(scenario())


def test_isolated_process_has_hard_timeout():
    async def scenario():
        await synthesize_isolated(
            ".",
            [("Hello", "en")],
            timeout_seconds=0.5,
            _worker=hanging_worker,
        )

    with pytest.raises(RuntimeError, match="ANSWER_AUDIO_UNAVAILABLE"):
        asyncio.run(scenario())


def test_cancellation_terminates_process():
    async def scenario():
        task = asyncio.create_task(
            synthesize_isolated(
                ".",
                [("Hello", "en")],
                timeout_seconds=20,
                _worker=hanging_worker,
            )
        )

        await asyncio.sleep(1)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_empty_segments_are_rejected():
    async def scenario():
        await synthesize_isolated(".", [], timeout_seconds=2)

    with pytest.raises(RuntimeError, match="ANSWER_AUDIO_INVALID"):
        asyncio.run(scenario())
