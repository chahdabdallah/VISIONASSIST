"""Bounded, dry-run-first retention for Member 2's protected frame evidence."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID


@dataclass(frozen=True)
class RetentionResult:
    cutoff_utc: datetime
    matched: int
    deleted: int
    dry_run: bool
    failed_frame_ids: tuple[UUID, ...] = ()


class FrameRetentionService:
    """Delete expired visual records in bounded pages; never logs media data."""

    def __init__(self, repository, *, retention_hours: int, batch_size: int = 200,
                 clock=None):
        if isinstance(retention_hours, bool) or not isinstance(retention_hours, int) or retention_hours < 0:
            raise ValueError("retention_hours must be a nonnegative integer")
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 1000:
            raise ValueError("batch_size must be between 1 and 1000")
        self.repository = repository
        self.retention_hours = retention_hours
        self.batch_size = batch_size
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def run(self, *, dry_run: bool = True, session_id: UUID | None = None,
            max_batches: int | None = None) -> RetentionResult:
        if session_id is not None and not isinstance(session_id, UUID):
            raise TypeError("session_id must be UUID")
        if max_batches is not None and (
            isinstance(max_batches, bool) or not isinstance(max_batches, int) or max_batches < 1
        ):
            raise ValueError("max_batches must be positive")
        now = self.clock()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() != timedelta(0):
            raise ValueError("clock must return a UTC-aware timestamp")
        cutoff = now.astimezone(timezone.utc) - timedelta(hours=self.retention_hours)
        matched = deleted = batches = 0
        failures = []
        cursor = None
        while max_batches is None or batches < max_batches:
            page = self.repository.list_expired_frames(
                cutoff, limit=self.batch_size, cursor=cursor, session_id=session_id,
            )
            if not page:
                break
            matched += len(page)
            batches += 1
            last = page[-1]
            cursor = (last.created_at, last.frame_id)
            if dry_run:
                continue
            for frame in page:
                try:
                    if self.repository.delete_frame(frame.session_id, frame.frame_id):
                        deleted += 1
                except Exception:
                    failures.append(frame.frame_id)
            if failures:
                break
        return RetentionResult(cutoff, matched, deleted, dry_run, tuple(failures))
