"""Real PostgreSQL test for read-only image reconciliation."""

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
from vision.storage.reconciliation import scan_orphaned_images


def test_reconciliation_with_real_database(tmp_path):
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
    referenced_id = uuid4()
    orphan_id = uuid4()

    store = ImageStore(tmp_path / "private-images")
    repository = PostgreSQLFrameRepository(store, factory)

    try:
        with factory() as db:
            db.add(
                User(
                    id=user_id,
                    email=f"reconcile-{user_id}@example.invalid",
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

        image = np.zeros((40, 60, 3), dtype=np.uint8)

        frame = SelectedFrame(
            frame_id=referenced_id,
            session_id=session_id,
            captured_at=datetime(2026, 10, 29, tzinfo=timezone.utc),
            image=image,
        )

        repository.save_selected(frame)

        # An image with no database record.
        store.save(orphan_id, image)

        report = scan_orphaned_images(
            store.root,
            session_factory=factory,
        )

        assert report.scanned == 2
        assert report.referenced == 1
        assert len(report.orphaned) == 1
        assert report.orphaned[0].frame_id == orphan_id

        # A scan must not delete either image.
        assert store.exists(referenced_id)
        assert store.exists(orphan_id)

    finally:
        with factory() as db:
            session = db.get(Session, session_id)
            if session is not None:
                db.delete(session)

            user = db.get(User, user_id)
            if user is not None:
                db.delete(user)

            db.commit()

        store.delete(referenced_id)
        store.delete(orphan_id)
        engine.dispose()
