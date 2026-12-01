"""Protected delivery through the real Member 2 image store."""

import cv2
import numpy as np
import pytest
import uuid

from backend.app.api import frames as frame_api
from test_auth_api import auth_client
from test_question_upload_api import upload_setup
from test_frame_endpoints import frame, headers
from vision.storage.image_store import ImageStore


@pytest.fixture
def image_setup(upload_setup, tmp_path, monkeypatch):
    client, db, audio_store = upload_setup
    store = ImageStore(tmp_path / "private-frames")
    calls = []

    def provide():
        calls.append(True)
        return store

    monkeypatch.setattr(frame_api, "get_image_store", provide)
    return client, db, store, calls


def saved_frame(db, store, **changes):
    row = frame(db, **changes)
    store.save(
        row.frame_id,
        np.full((80, 100, 3), 120, dtype=np.uint8),
    )
    db.commit()
    return row.frame_id


def image(client, frame_id, authenticated=True):
    return client.get(
        f"/api/v1/frames/{frame_id}/image",
        headers=headers() if authenticated else {},
    )


def test_real_store_image_delivered_privately(image_setup):
    client, db, store, calls = image_setup
    frame_id = saved_frame(db, store)

    response = image(client, frame_id)

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "Authorization" in response.headers["vary"]
    decoded = cv2.imdecode(
        np.frombuffer(response.content, dtype=np.uint8),
        cv2.IMREAD_COLOR,
    )
    assert decoded.shape == (80, 100, 3)
    assert calls == [True]


def test_image_requires_auth_before_storage(image_setup):
    client, db, store, calls = image_setup
    frame_id = saved_frame(db, store)

    assert image(client, frame_id, authenticated=False).status_code == 401
    assert calls == []


def test_unknown_frame_never_opens_store(image_setup):
    client, db, store, calls = image_setup

    assert image(client, uuid.uuid4()).status_code == 404
    assert calls == []


def test_other_owner_cannot_read_image(image_setup):
    from sqlalchemy import select
    from backend.app.models.identity import User
    from backend.app.core.security import create_access_token
    from test_question_upload_api import USER_ID

    client, db, store, calls = image_setup
    frame_id = saved_frame(db, store)
    other = db.scalar(select(User).where(User.id != USER_ID))

    response = client.get(
        f"/api/v1/frames/{frame_id}/image",
        headers={
            "Authorization": "Bearer " + create_access_token(other.id),
        },
    )

    assert response.status_code == 404
    assert calls == []


def test_missing_image_returns_private_404(image_setup):
    client, db, store, calls = image_setup
    row = frame(db)
    db.commit()

    response = image(client, row.frame_id)

    assert response.status_code == 404
    assert "no-store" in response.headers["cache-control"]
    assert "synthetic-private-image" not in response.text


def test_deleted_record_denies_existing_image(image_setup):
    from vision.storage.orm_models import VisualFrame

    client, db, store, calls = image_setup
    frame_id = saved_frame(db, store)
    db.delete(db.get(VisualFrame, frame_id))
    db.commit()

    assert store.exists(frame_id)
    assert image(client, frame_id).status_code == 404
    assert calls == []


def test_deleted_file_is_unavailable(image_setup):
    client, db, store, calls = image_setup
    frame_id = saved_frame(db, store)
    store.delete(frame_id)

    assert image(client, frame_id).status_code == 404


def test_dimension_mismatch_rejected(image_setup):
    client, db, store, calls = image_setup
    frame_id = saved_frame(db, store, width=99)

    response = image(client, frame_id)

    assert response.status_code == 503
    assert "no-store" in response.headers["cache-control"]


def test_excessive_dimensions_rejected_before_load(image_setup):
    client, db, store, calls = image_setup
    row = frame(db, width=100_000, height=100_000)
    db.commit()

    assert image(client, row.frame_id).status_code == 503
    assert calls == []


def test_storage_failure_hides_private_details(image_setup, monkeypatch):
    client, db, store, calls = image_setup
    frame_id = saved_frame(db, store)

    def broken_load(frame_id):
        raise RuntimeError("PRIVATE_STORAGE_PATH_AND_INTERNAL_DETAILS")

    monkeypatch.setattr(store, "load", broken_load)
    response = image(client, frame_id)

    assert response.status_code == 503
    assert "PRIVATE_STORAGE" not in response.text
    assert "no-store" in response.headers["cache-control"]


def test_dashboard_reads_images_from_the_folder_the_worker_saves_to(monkeypatch, tmp_path):
    from backend.app.api import frames as frame_api

    monkeypatch.delenv("VISION_IMAGE_STORAGE_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    store = frame_api.get_image_store()
    assert store.root == (tmp_path / "VISIONASSIST" / "frames").resolve()
