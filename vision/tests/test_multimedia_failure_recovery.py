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


class FailingDatabase:
    def __init__(self):
        self.rollback_called = False
        self.commit_called = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False

    def get(self, model, frame_id):
        return None

    def add(self, record):
        self.record = record

    def flush(self):
        raise RuntimeError("Simulated database failure")

    def commit(self):
        self.commit_called = True

    def rollback(self):
        self.rollback_called = True


def test_database_failure_removes_new_image(tmp_path, monkeypatch):
    database = FailingDatabase()

    monkeypatch.setattr(
        repository_module,
        "_orm",
        lambda: (FakeFrame, None, None, None)
    )

    store = ImageStore(tmp_path / "private-images")

    repo = PostgreSQLFrameRepository(
        image_store=store,
        session_factory=lambda: database
    )

    frame = SelectedFrame(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime(2026, 10, 28, tzinfo=timezone.utc),
        image=np.zeros((40, 60, 3), dtype=np.uint8)
    )

    with pytest.raises(RuntimeError, match="Simulated database failure"):
        repo.save_selected(frame)

    assert database.commit_called is False
    assert database.rollback_called is True
    assert store.exists(frame.frame_id) is False

    assert list((tmp_path / "private-images").glob("*.jpg")) == []


def test_existing_jpeg_is_not_deleted_on_duplicate_save(tmp_path, monkeypatch):
    database = FailingDatabase()

    monkeypatch.setattr(
        repository_module,
        "_orm",
        lambda: (FakeFrame, None, None, None)
    )

    store = ImageStore(tmp_path / "private-images")

    repo = PostgreSQLFrameRepository(
        image_store=store,
        session_factory=lambda: database
    )

    frame = SelectedFrame(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime(2026, 10, 28, tzinfo=timezone.utc),
        image=np.zeros((40, 60, 3), dtype=np.uint8)
    )

    store.save(frame.frame_id, frame.image)

    original_bytes = (
        tmp_path / "private-images" / f"{frame.frame_id}.jpg"
    ).read_bytes()

    with pytest.raises(FileExistsError):
        repo.save_selected(frame)

    saved_path = tmp_path / "private-images" / f"{frame.frame_id}.jpg"

    assert saved_path.exists()
    assert saved_path.read_bytes() == original_bytes
    assert database.commit_called is False


def test_successful_commit_preserves_image_if_response_fails(tmp_path, monkeypatch):
    class SuccessfulDatabase(FailingDatabase):
        def flush(self):
            pass

        def commit(self):
            self.commit_called = True

    database = SuccessfulDatabase()

    monkeypatch.setattr(
        repository_module,
        "_orm",
        lambda: (FakeFrame, None, None, None)
    )

    def fail_record(record):
        raise RuntimeError("Simulated response failure")

    monkeypatch.setattr(repository_module, "_record", fail_record)

    store = ImageStore(tmp_path / "private-images")

    repo = PostgreSQLFrameRepository(
        image_store=store,
        session_factory=lambda: database
    )

    frame = SelectedFrame(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime(2026, 10, 28, tzinfo=timezone.utc),
        image=np.zeros((40, 60, 3), dtype=np.uint8)
    )

    with pytest.raises(RuntimeError, match="Simulated response failure"):
        repo.save_selected(frame)

    assert database.commit_called is True
    assert database.rollback_called is False
    assert store.exists(frame.frame_id) is True


def test_duplicate_frame_with_different_metadata_is_rejected(tmp_path, monkeypatch):
    frame_id = uuid4()
    session_id = uuid4()
    captured_at = datetime(2026, 10, 28, tzinfo=timezone.utc)

    class ExistingDatabase(FailingDatabase):
        def get(self, model, key):
            return FakeFrame(
                frame_id=frame_id,
                session_id=session_id,
                captured_at=captured_at,
                image_path=f"{frame_id}.jpg",
                width=60,
                height=40,
                processing_status="pending"
            )

    database = ExistingDatabase()

    monkeypatch.setattr(
        repository_module,
        "_orm",
        lambda: (FakeFrame, None, None, None)
    )

    store = ImageStore(tmp_path / "private-images")

    repo = PostgreSQLFrameRepository(
        image_store=store,
        session_factory=lambda: database
    )

    frame = SelectedFrame(
        frame_id=frame_id,
        session_id=session_id,
        captured_at=captured_at,
        image=np.zeros((80, 100, 3), dtype=np.uint8)
    )

    with pytest.raises(ValueError, match="conflicts with existing frame metadata"):
        repo.save_selected(frame)

    assert database.commit_called is False
    assert store.exists(frame_id) is False
