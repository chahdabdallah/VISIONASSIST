from uuid import uuid4

import cv2
import numpy as np
import pytest

from vision.storage.image_store import ImageStore


def test_save_and_load_image(tmp_path):
    store = ImageStore(tmp_path / "private-images")
    frame_id = uuid4()
    image = np.zeros((100, 200, 3), dtype=np.uint8)

    key = store.save(frame_id, image)
    loaded = store.load(frame_id)

    assert key == f"{frame_id}.jpg"
    assert loaded is not None
    assert loaded.shape == image.shape
    assert loaded.dtype == np.uint8
    assert store.exists(frame_id)


def test_duplicate_frame_is_rejected(tmp_path):
    store = ImageStore(tmp_path / "images")
    frame_id = uuid4()
    image = np.zeros((50, 50, 3), dtype=np.uint8)

    store.save(frame_id, image)

    with pytest.raises(FileExistsError):
        store.save(frame_id, image)


def test_missing_image_returns_none(tmp_path):
    store = ImageStore(tmp_path / "images")

    assert store.load(uuid4()) is None


def test_delete_is_idempotent(tmp_path):
    store = ImageStore(tmp_path / "images")
    frame_id = uuid4()
    image = np.zeros((40, 40, 3), dtype=np.uint8)

    store.save(frame_id, image)

    assert store.delete(frame_id) is True
    assert store.delete(frame_id) is False
    assert store.exists(frame_id) is False


def test_rejects_invalid_image(tmp_path):
    store = ImageStore(tmp_path / "images")

    with pytest.raises(ValueError):
        store.save(uuid4(), np.zeros((100, 100), dtype=np.uint8))


def test_rejects_invalid_frame_id(tmp_path):
    store = ImageStore(tmp_path / "images")

    with pytest.raises(TypeError):
        store.load("../private.jpg")


def test_saved_file_is_valid_jpeg(tmp_path):
    store = ImageStore(tmp_path / "images")
    frame_id = uuid4()
    image = np.full((60, 80, 3), 128, dtype=np.uint8)

    store.save(frame_id, image)

    saved_path = tmp_path / "images" / f"{frame_id}.jpg"

    assert saved_path.is_file()
    assert cv2.imread(str(saved_path)) is not None
    assert saved_path.read_bytes().startswith(b"\xff\xd8")
