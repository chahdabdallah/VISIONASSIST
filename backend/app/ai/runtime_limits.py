"""Bounded, privacy-safe AI stage execution for Python 3.11."""

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")

STAGES = frozenset({"stt", "retrieval", "vlm", "tts"})


class StageError(Exception):
    def __init__(self, stage: str, code: str):
        self.stage = stage
        self.code = code
        super().__init__(f"{stage}: {code}")


@dataclass(frozen=True)
class StagePolicy:
    timeout_seconds: float
    retries: int = 0
    backoff_seconds: float = 0.1

    def __post_init__(self):
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if not 0 <= self.retries <= 3:
            raise ValueError("retries must be between 0 and 3")
        if self.backoff_seconds < 0:
            raise ValueError("backoff_seconds must be nonnegative")


class BoundedStageRunner:
    def __init__(
        self,
        max_parallel: int = 1,
        max_pending: int = 4,
        on_metric: Callable[[str, str, float], None] | None = None,
    ):
        if max_parallel < 1 or max_pending < max_parallel:
            raise ValueError("Invalid concurrency limits")

        self._slots = asyncio.Semaphore(max_parallel)
        self._max_pending = max_pending
        self._pending = 0
        self._lock = threading.Lock()
        self._on_metric = on_metric

    @property
    def pending(self) -> int:
        with self._lock:
            return self._pending

    async def run(
        self,
        stage: str,
        operation: Callable[[], Awaitable[T]],
        policy: StagePolicy,
    ) -> T:
        if stage not in STAGES:
            raise ValueError("Unknown AI stage")

        with self._lock:
            if self._pending >= self._max_pending:
                raise StageError(stage, "overloaded")
            self._pending += 1

        start = time.monotonic()
        outcome = "failed"

        try:
            async with self._slots:
                for attempt in range(policy.retries + 1):
                    try:
                        result = await asyncio.wait_for(
                            operation(),
                            timeout=policy.timeout_seconds,
                        )
                        outcome = "completed"
                        return result

                    except TimeoutError:
                        if attempt == policy.retries:
                            outcome = "timeout"
                            raise StageError(stage, "timeout") from None

                        await asyncio.sleep(
                            policy.backoff_seconds * (2 ** attempt)
                        )

                    except asyncio.CancelledError:
                        outcome = "cancelled"
                        raise

                    except Exception:
                        outcome = "failed"
                        # Do not expose transcripts, image data, or secrets.
                        raise StageError(stage, "execution_failed") from None

            raise StageError(stage, "execution_failed")

        finally:
            elapsed = time.monotonic() - start

            with self._lock:
                self._pending -= 1

            if self._on_metric is not None:
                try:
                    self._on_metric(stage, outcome, elapsed)
                except Exception:
                    pass
