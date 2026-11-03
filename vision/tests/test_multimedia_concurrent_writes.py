"""Real PostgreSQL concurrent frame-persistence regression."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier
from uuid import uuid4

import numpy as np
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from backend.app.models.identity import Session, User
from vision.storage.image_store import ImageStore
from vision.storage.models import SelectedFrame
from vision.storage.orm_models import VisualFrame
from vision.storage.repository import PostgreSQLFrameRepository


def test_two_writers_same_frame_id(tmp_path, monkeypatch):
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
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    user_id = uuid4()
    session_id = uuid4()
    frame_id = uuid4()

    store = ImageStore(tmp_path / "private-images")
    original_save = store.save
    barrier = Barrier(2, timeout=15)

    def coordinated_save(id_value, image):
        barrier.wait()
        return original_save(id_value, image)

    monkeypatch.setattr(store, "save", coordinated_save)

    try:
        with factory() as db:
            db.add(User(
                id=user_id,
                email=f"concurrent-{user_id}@example.invalid",
                password_hash="synthetic-test-only",
            ))
            db.flush()
            db.add(Session(
                id=session_id,
                user_id=user_id,
                room_name=f"visionassist_{session_id}",
                status="active",
            ))
            db.commit()

        frame = SelectedFrame(
            frame_id=frame_id,
            session_id=session_id,
            captured_at=datetime(2026, 10, 29, tzinfo=timezone.utc),
            image=np.zeros((40, 60, 3), dtype=np.uint8),
        )

        def persist():
            repo = PostgreSQLFrameRepository(store, factory)
            try:
                return ("success", repo.save_selected(frame))
            except FileExistsError:
                return ("conflict", None)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(persist) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]

        assert sorted(result[0] for result in results) == [
            "conflict",
            "success",
        ]

        with factory() as db:
            rows = db.scalars(
                select(VisualFrame).where(
                    VisualFrame.frame_id == frame_id,
                    VisualFrame.session_id == session_id,
                )
            ).all()

            assert len(rows) == 1

        assert store.exists(frame_id)
        assert store.matches_image(frame_id, frame.image)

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
