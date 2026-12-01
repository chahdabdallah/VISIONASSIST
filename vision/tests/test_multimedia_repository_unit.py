"""Fast validation without requiring Member 3's database files."""
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from datetime import datetime, timezone

import pytest

from vision.storage.repository import _box, PostgreSQLFrameRepository


def test_orm_loads_session_fk_target_in_isolated_process():
    root = Path(__file__).resolve().parents[2]
    code = (
        "from vision.storage.repository import _orm; "
        "from database.base import Base; "
        "_orm(); "
        "assert 'sessions' in Base.metadata.tables"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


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
