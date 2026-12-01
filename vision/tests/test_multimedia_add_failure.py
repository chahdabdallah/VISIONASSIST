from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pytest

import vision.storage.repository as repository_module
from vision.storage.image_store import ImageStore
from vision.storage.models import SelectedFrame
from vision.storage.repository import PostgreSQLFrameRepository


class FakeFrame:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class AddFailureDatabase:
    def __init__(self):
        self.rollback_called = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, model, frame_id):
        return None

    def add(self, row):
        raise RuntimeError("Simulated add failure")

    def rollback(self):
        self.rollback_called = True


def test_add_failure_removes_new_image(tmp_path, monkeypatch):
    monkeypatch.setattr(
        repository_module,
        "_orm",
        lambda: (FakeFrame, None, None, None),
    )

    db = AddFailureDatabase()
    store = ImageStore(tmp_path / "private-images")

    repo = PostgreSQLFrameRepository(
        image_store=store,
        session_factory=lambda: db,
    )

    frame = SelectedFrame(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime(2026, 10, 29, tzinfo=timezone.utc),
        image=np.zeros((40, 60, 3), dtype=np.uint8),
    )

    with pytest.raises(RuntimeError, match="Simulated add failure"):
        repo.save_selected(frame)

    assert db.rollback_called
    assert not store.exists(frame.frame_id)
