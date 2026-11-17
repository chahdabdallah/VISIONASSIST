"""Privacy-safe health monitoring for the persisted AI worker."""

from dataclasses import dataclass
from time import monotonic
from collections import Counter
import logging


logger = logging.getLogger(__name__)


@dataclass
class PipelineMonitor:
    failure_threshold: int = 3
    completed_iterations: int = 0
    idle_iterations: int = 0
    failed_iterations: int = 0
    consecutive_failures: int = 0
    last_success_at: float | None = None
    last_failure_at: float | None = None
    stage_outcomes: Counter = None
    stage_last_seconds: dict[str, float] = None

    def __post_init__(self):
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be positive")
        if self.stage_outcomes is None:
            self.stage_outcomes = Counter()
        if self.stage_last_seconds is None:
            self.stage_last_seconds = {}

    def record_stage(self, stage: str, outcome: str, elapsed: float) -> None:
        if stage not in {"stt", "retrieval", "vlm", "tts"}:
            return
        if outcome not in {"completed", "failed", "timeout", "cancelled"}:
            outcome = "failed"
        self.stage_outcomes[f"{stage}.{outcome}"] += 1
        self.stage_last_seconds[stage] = max(0.0, float(elapsed))
        logger.info(
            "question_ai_stage_finished stage=%s outcome=%s elapsed_seconds=%.3f",
            stage, outcome, max(0.0, float(elapsed)),
        )

    @property
    def status(self) -> str:
        if self.consecutive_failures >= self.failure_threshold:
            return "unavailable"
        return "ready"

    def record_success(self, *, worked: bool) -> None:
        if worked:
            self.completed_iterations += 1
        else:
            self.idle_iterations += 1

        self.consecutive_failures = 0
        self.last_success_at = monotonic()

    def record_failure(self) -> None:
        self.failed_iterations += 1
        self.consecutive_failures += 1
        self.last_failure_at = monotonic()

    def next_poll_delay(self) -> float:
        # Normal idle polling stays at 0.5 seconds.
        if self.consecutive_failures == 0:
            return 0.5

        # Exponential retry delay, capped at 4 seconds.
        exponent = min(self.consecutive_failures, 5)
        return min(0.125 * (2 ** exponent), 4.0)

    def snapshot(self) -> dict:
        return {
            "status": self.status,
            "completed_iterations": self.completed_iterations,
            "idle_iterations": self.idle_iterations,
            "failed_iterations": self.failed_iterations,
            "consecutive_failures": self.consecutive_failures,
        }

    def stage_snapshot(self) -> dict:
        """Internal metrics; keep stage details out of the public health schema."""
        return {
            "outcomes": dict(self.stage_outcomes),
            "last_seconds": dict(self.stage_last_seconds),
        }
