import asyncio
from uuid import uuid4

import pytest
from livekit import rtc

from vision.ingestion.frame_buffer import FrameBuffer
from vision.ingestion.livekit_subscriber import LiveKitSubscriber, ConnectionState


def make_subscriber():
    session_id = uuid4()

    return LiveKitSubscriber(
        session_id=session_id,
        buffer=FrameBuffer(max_size=30),
        server_url="ws://localhost:7880",
        participant_identity=f"vision_{session_id}",
    )


@pytest.mark.asyncio
async def test_connect_succeeds_on_first_attempt(monkeypatch):
    subscriber = make_subscriber()
    attempts = []

    async def fake_connect(token):
        attempts.append(token)
        subscriber.state = ConnectionState.CONNECTED

    async def token_provider():
        return "synthetic-token"

    monkeypatch.setattr(subscriber, "connect", fake_connect)

    await subscriber.connect_with_retry(token_provider, initial_delay=0.01)

    assert attempts == ["synthetic-token"]
    assert subscriber.state == ConnectionState.CONNECTED


@pytest.mark.asyncio
async def test_retry_succeeds_after_temporary_failures(monkeypatch):
    subscriber = make_subscriber()
    attempts = []

    async def fake_connect(token):
        attempts.append(token)

        if len(attempts) < 3:
            raise ConnectionError("Synthetic temporary failure")

        subscriber.state = ConnectionState.CONNECTED

    async def token_provider():
        return "synthetic-token"

    monkeypatch.setattr(subscriber, "connect", fake_connect)

    await subscriber.connect_with_retry(
        token_provider,
        max_attempts=3,
        initial_delay=0.01,
        max_delay=0.02,
    )

    assert len(attempts) == 3
    assert subscriber.state == ConnectionState.CONNECTED


@pytest.mark.asyncio
async def test_retry_stops_after_maximum_attempts(monkeypatch):
    subscriber = make_subscriber()
    attempts = 0

    async def fake_connect(token):
        nonlocal attempts
        attempts += 1
        raise ConnectionError("Synthetic server unavailable")

    async def token_provider():
        return "synthetic-token"

    monkeypatch.setattr(subscriber, "connect", fake_connect)

    with pytest.raises(ConnectionError):
        await subscriber.connect_with_retry(
            token_provider,
            max_attempts=3,
            initial_delay=0.01,
            max_delay=0.02,
        )

    assert attempts == 3
    assert subscriber.state == ConnectionState.FAILED


@pytest.mark.asyncio
async def test_authorization_failure_is_not_retried(monkeypatch):
    subscriber = make_subscriber()
    attempts = 0

    async def fake_connect(token):
        nonlocal attempts
        attempts += 1
        raise PermissionError("Synthetic unauthorized room")

    async def token_provider():
        return "synthetic-token"

    monkeypatch.setattr(subscriber, "connect", fake_connect)

    with pytest.raises(PermissionError):
        await subscriber.connect_with_retry(
            token_provider,
            max_attempts=5,
            initial_delay=0.01,
        )

    assert attempts == 1


@pytest.mark.asyncio
async def test_retry_requests_fresh_credentials(monkeypatch):
    subscriber = make_subscriber()
    tokens = []

    async def token_provider():
        token = f"synthetic-token-{len(tokens) + 1}"
        tokens.append(token)
        return token

    async def fake_connect(token):
        if token == "synthetic-token-1":
            raise ConnectionError("Synthetic connection failure")

        subscriber.state = ConnectionState.CONNECTED

    monkeypatch.setattr(subscriber, "connect", fake_connect)

    await subscriber.connect_with_retry(
        token_provider,
        max_attempts=3,
        initial_delay=0.01,
    )

    assert tokens == ["synthetic-token-1", "synthetic-token-2"]
    assert subscriber.state == ConnectionState.CONNECTED


@pytest.mark.asyncio
async def test_shutdown_interrupts_retry_delay(monkeypatch):
    subscriber = make_subscriber()
    first_attempt = asyncio.Event()

    async def fake_connect(token):
        first_attempt.set()
        raise ConnectionError("Synthetic server unavailable")

    async def token_provider():
        return "synthetic-token"

    monkeypatch.setattr(subscriber, "connect", fake_connect)

    retry_task = asyncio.create_task(
        subscriber.connect_with_retry(
            token_provider,
            max_attempts=5,
            initial_delay=10.0,
            max_delay=10.0,
        )
    )

    try:
        await asyncio.wait_for(first_attempt.wait(), timeout=2.0)
        await subscriber.disconnect()

        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(retry_task, timeout=2.0)

        assert subscriber.state == ConnectionState.STOPPED
    finally:
        if not retry_task.done():
            retry_task.cancel()
        await asyncio.gather(retry_task, return_exceptions=True)


def test_invalid_retry_configuration():
    subscriber = make_subscriber()

    with pytest.raises(TypeError):
        asyncio.run(subscriber.connect_with_retry(None))

    async def token_provider():
        return "synthetic-token"

    with pytest.raises(ValueError):
        asyncio.run(
            subscriber.connect_with_retry(token_provider, max_attempts=0)
        )

    with pytest.raises(ValueError):
        asyncio.run(
            subscriber.connect_with_retry(
                token_provider,
                initial_delay=-1,
            )
        )
