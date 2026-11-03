from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pytest

from vision.storage.image_store import ImageStore
from vision.storage.models import SelectedFrame
from vision.storage.repository import PostgreSQLFrameRepository
import vision.storage.repository as repository_module


class FakeFrame:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class AmbiguousCommitDatabase:
    def __init__(self):
        self.rollback_called = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False

    def get(self, model, frame_id):
        return None

    def add(self, row):
        self.row = row

    def flush(self):
        pass

    def commit(self):
        raise ConnectionError("Commit outcome unknown")

    def rollback(self):
        self.rollback_called = True


def test_ambiguous_commit_does_not_delete_image(tmp_path, monkeypatch):
    database = AmbiguousCommitDatabase()

    monkeypatch.setattr(
        repository_module,
        "_orm",
        lambda: (FakeFrame, None, None, None),
    )

    store = ImageStore(tmp_path / "private-images")

    repo = PostgreSQLFrameRepository(
        image_store=store,
        session_factory=lambda: database,
    )

    frame = SelectedFrame(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime(2026, 10, 29, tzinfo=timezone.utc),
        image=np.zeros((40, 60, 3), dtype=np.uint8),
    )

    with pytest.raises(ConnectionError, match="Commit outcome unknown"):
        repo.save_selected(frame)

    assert store.exists(frame.frame_id)
    assert database.rollback_called
