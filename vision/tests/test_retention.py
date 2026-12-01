from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from vision.storage.retention import FrameRetentionService


class Repository:
    def __init__(self, items):
        self.items = list(items)
        self.deleted = []

    def list_expired_frames(self, cutoff, *, limit, cursor=None, session_id=None):
        rows = [item for item in self.items
                if item.created_at <= cutoff
                and (session_id is None or item.session_id == session_id)
                and (cursor is None or (item.created_at, item.frame_id) > cursor)]
        return sorted(rows, key=lambda row: (row.created_at, row.frame_id))[:limit]

    def delete_frame(self, session_id, frame_id):
        self.deleted.append((session_id, frame_id))
        self.items = [item for item in self.items if item.frame_id != frame_id]
        return True


def item(session_id, created_at):
    from vision.storage.repository import ExpiredFrame
    return ExpiredFrame(session_id, uuid4(), created_at)


def test_retention_dry_run_counts_across_bounded_pages_without_deleting():
    now = datetime(2026, 11, 15, tzinfo=timezone.utc)
    session = uuid4()
    repository = Repository([item(session, now - timedelta(days=2)) for _ in range(5)])
    service = FrameRetentionService(repository, retention_hours=24, batch_size=2,
                                    clock=lambda: now)

    result = service.run(dry_run=True)

    assert result.matched == 5
    assert result.deleted == 0
    assert len(repository.items) == 5


def test_retention_applies_idempotent_bounded_deletions():
    now = datetime(2026, 11, 15, tzinfo=timezone.utc)
    session = uuid4()
    repository = Repository([item(session, now - timedelta(days=2)) for _ in range(5)])
    service = FrameRetentionService(repository, retention_hours=24, batch_size=2,
                                    clock=lambda: now)

    result = service.run(dry_run=False)

    assert result.matched == result.deleted == 5
    assert repository.items == []
    assert service.run(dry_run=False).deleted == 0


def test_retention_rejects_non_utc_clock_and_invalid_configuration():
    with pytest.raises(ValueError):
        FrameRetentionService(Repository([]), retention_hours=-1)
    with pytest.raises(ValueError):
        FrameRetentionService(Repository([]), retention_hours=1,
                              clock=lambda: datetime(2026, 1, 1)) .run()
