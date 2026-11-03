"""Fast validation without requiring Member 3's database files."""
from uuid import uuid4
from datetime import datetime, timezone

import pytest

from vision.storage.repository import _box, PostgreSQLFrameRepository


def test_box_valid():
    assert _box((0, 0, 12, 20)) == [0., 0., 12., 20.]


@pytest.mark.parametrize('box', [(1, 1, 0, 3), (-1, 0, 5, 5), (0, 0, 0, 2),
                                 (0, 0, float('nan'), 4), (0, 1, 2)])
def test_box_invalid(box):
    with pytest.raises(ValueError):
        _box(box)


def test_limit_validation():
    repo = PostgreSQLFrameRepository(session_factory=lambda: None)
    for limit in (0, 501, -1, 1.5):
        with pytest.raises(ValueError):
            repo.list_frames(uuid4(), limit=limit)


def test_datetime_filter_requires_utc():
    repo = PostgreSQLFrameRepository(session_factory=lambda: None)
    with pytest.raises(ValueError):
        repo.list_frames(uuid4(), start=datetime(2026, 1, 1))
