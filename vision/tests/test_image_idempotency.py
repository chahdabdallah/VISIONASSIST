from uuid import uuid4

import numpy as np
import pytest

from vision.storage.image_store import ImageStore


def test_identical_image_matches_existing_jpeg(tmp_path):
    store = ImageStore(tmp_path / "private")
    frame_id = uuid4()
    image = np.zeros((40, 60, 3), dtype=np.uint8)

    store.save(frame_id, image)

    assert store.matches_image(frame_id, image)


def test_different_image_same_dimensions_does_not_match(tmp_path):
    store = ImageStore(tmp_path / "private")
    frame_id = uuid4()

    original = np.zeros((40, 60, 3), dtype=np.uint8)
    changed = np.full((40, 60, 3), 255, dtype=np.uint8)

    store.save(frame_id, original)

    assert not store.matches_image(frame_id, changed)


def test_missing_jpeg_does_not_match(tmp_path):
    store = ImageStore(tmp_path / "private")

    image = np.zeros((40, 60, 3), dtype=np.uint8)

    assert not store.matches_image(uuid4(), image)


def test_comparison_does_not_modify_existing_jpeg(tmp_path):
    store = ImageStore(tmp_path / "private")
    frame_id = uuid4()

    original = np.zeros((40, 60, 3), dtype=np.uint8)
    changed = np.full((40, 60, 3), 255, dtype=np.uint8)

    store.save(frame_id, original)

    path = tmp_path / "private" / f"{frame_id}.jpg"
    saved_bytes = path.read_bytes()

    assert not store.matches_image(frame_id, changed)
    assert path.read_bytes() == saved_bytes
