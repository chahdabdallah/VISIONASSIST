"""PostgreSQL integration regression for conflicting frame retries."""

import os
from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from backend.app.models.identity import Session, User
from vision.storage.image_store import ImageStore
from vision.storage.models import SelectedFrame
from vision.storage.repository import PostgreSQLFrameRepository


def test_duplicate_frame_rejects_changed_image_content(tmp_path):
    url = os.getenv("TEST_DATABASE_URL")

    if not url:
        pytest.skip("TEST_DATABASE_URL is required")

    parsed = make_url(url)

    if (
        parsed.drivername != "postgresql+psycopg"
        or parsed.database != "visionassist_test"
    ):
        pytest.fail("Only visionassist_test is permitted")

    engine = create_engine(url, hide_parameters=True)

    user_id = uuid4()
    session_id = uuid4()
    frame_id = uuid4()

    factory = sessionmaker(bind=engine, expire_on_commit=False)

    store = ImageStore(tmp_path / "private-images")
    repository = PostgreSQLFrameRepository(store, factory)

    try:
        with factory() as db:
            db.add(
                User(
                    id=user_id,
                    email=f"duplicate-{user_id}@example.invalid",
                    password_hash="synthetic-test-only",
                )
            )
            db.flush()
            db.add(
                Session(
                    id=session_id,
                    user_id=user_id,
                    room_name=f"visionassist_{session_id}",
                    status="active",
                )
            )
            db.commit()

        captured_at = datetime(2026, 10, 29, tzinfo=timezone.utc)

        original = SelectedFrame(
            frame_id=frame_id,
            session_id=session_id,
            captured_at=captured_at,
            image=np.zeros((40, 60, 3), dtype=np.uint8),
        )

        conflicting = SelectedFrame(
            frame_id=frame_id,
            session_id=session_id,
            captured_at=captured_at,
            image=np.full((40, 60, 3), 255, dtype=np.uint8),
        )

        repository.save_selected(original)

        assert repository.save_selected(original).frame_id == frame_id

        with pytest.raises(ValueError, match="existing image content"):
            repository.save_selected(conflicting)

        saved = store.load(frame_id)

        assert saved is not None
        assert np.max(saved) == 0

    finally:
        with factory() as db:
            session = db.get(Session, session_id)

            if session is not None:
                db.delete(session)

            user = db.get(User, user_id)

            if user is not None:
                db.delete(user)

            db.commit()

        store.delete(frame_id)
        engine.dispose()
