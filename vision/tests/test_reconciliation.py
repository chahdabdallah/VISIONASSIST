from uuid import uuid4

import numpy as np

from vision.storage.image_store import ImageStore
from vision.storage.reconciliation import scan_orphaned_images


class FakeDatabase:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False

    def scalar(self, query):
        return None


def test_orphan_scan_is_read_only(tmp_path):
    store = ImageStore(tmp_path / "private-images")

    frame_id = uuid4()
    image = np.zeros((20, 30, 3), dtype=np.uint8)

    store.save(frame_id, image)

    report = scan_orphaned_images(
        store.root,
        session_factory=lambda: FakeDatabase(),
    )

    assert report.scanned == 1
    assert report.referenced == 0
    assert len(report.orphaned) == 1
    assert report.orphaned[0].frame_id == frame_id

    # Reconciliation must never delete an image.
    assert store.exists(frame_id)


def test_invalid_filename_is_reported(tmp_path):
    store = ImageStore(tmp_path / "private-images")

    invalid = store.root / "not-a-uuid.jpg"
    invalid.write_bytes(b"synthetic-test")

    report = scan_orphaned_images(
        store.root,
        session_factory=lambda: FakeDatabase(),
    )

    assert report.scanned == 1
    assert report.invalid_filenames == ("not-a-uuid.jpg",)
    assert invalid.exists()


def test_empty_storage_directory(tmp_path):
    store = ImageStore(tmp_path / "private-images")

    report = scan_orphaned_images(
        store.root,
        session_factory=lambda: FakeDatabase(),
    )

    assert report.scanned == 0
    assert report.referenced == 0
    assert report.orphaned == ()
