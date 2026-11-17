"""Real PostgreSQL integration checks, opt-in via TEST_DATABASE_URL.

Only run against an explicitly named isolated test DB; never production.
"""
import os
import asyncio
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest


def test_postgresql_schema_and_repository(tmp_path):
    url = os.environ.get('TEST_DATABASE_URL', '')
    if not url:
        pytest.skip('Provide TEST_DATABASE_URL for an isolated PostgreSQL test database')
    from sqlalchemy.engine import make_url
    parsed = make_url(url)
    if parsed.drivername != 'postgresql+psycopg' or 'test' not in (parsed.database or '').lower():
        pytest.fail('TEST_DATABASE_URL must use psycopg and name a database containing test')
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from vision.storage.orm_models import VisualFrame
    from vision.storage.models import SelectedFrame, OCRResult, DetectionResult
    from vision.storage.repository import PostgreSQLFrameRepository
    from vision.storage.image_store import ImageStore

    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as conn:
        assert conn.execute(text('SELECT extname FROM pg_extension WHERE extname = :name'), {'name': 'vector'}).scalar_one() == 'vector'
        for name in ('visual_frames', 'frame_ocr', 'frame_objects', 'vision_processing_events', 'sessions'):
            assert conn.execute(text('SELECT to_regclass(:name)'), {'name': name}).scalar_one() is not None

    # This test assumes approved shared migrations already applied. It seeds its
    # own user and session in a transaction and rolls them back by DELETE at end.
    from backend.app.models.identity import User, Session
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    user_id, s1, s2 = uuid4(), uuid4(), uuid4()
    frame_id = uuid4()
    with sf() as db:
        db.add(User(id=user_id, email=f'test-{user_id}@example.invalid',password_hash='synthetic-only'))
        db.flush()
        db.add_all([Session(id=s, user_id=user_id, status='active', room_name=f'visionassist_{s}') for s in (s1, s2)])
        db.commit()
    store = ImageStore(tmp_path/'private-images')
    repo = PostgreSQLFrameRepository(store, sf)
    try:
        capture = datetime(2026, 10, 28, tzinfo=timezone.utc)
        chosen = SelectedFrame(frame_id=frame_id, session_id=s1, captured_at=capture,
                               image=np.zeros((12, 18, 3), np.uint8))
        result = repo.save_selected(chosen)
        assert result.frame_id == frame_id and store.exists(frame_id)
        assert repo.save_selected(chosen).frame_id == frame_id
        assert repo.get(s2, frame_id) is None
        assert repo.get(s1, frame_id).width == 18
        assert [x.frame_id for x in repo.list_frames(s1, limit=10)] == [frame_id]
        assert repo.list_frames(s1, start=capture + timedelta(days=1)) == []
        ocr_id, obj_id = uuid4(),uuid4()
        assert repo.add_ocr(s1,frame_id,[OCRResult('Exit','exit',0.9,(0,0,4,4))],ids=[ocr_id])
        assert repo.add_ocr(s1,frame_id,[OCRResult('Exit','exit',0.9,(0,0,4,4))],ids=[ocr_id])
        assert repo.add_objects(s1,frame_id,[DetectionResult('chair',0.8,(0,0,8,9),'detector-test')],ids=[obj_id])
        assert len(repo.get_annotations(s1,frame_id)['ocr']) == 1
        assert len(repo.get_annotations(s1,frame_id)['objects']) == 1
        assert repo.set_status(s1,frame_id,'completed')
        assert repo.delete_frame(s2,frame_id) is False
        from vision.storage.reconciliation import inspect_integrity
        from vision.storage.retention import FrameRetentionService
        integrity = inspect_integrity(store.root, session_id=s1, session_factory=sf)
        assert integrity.frame_count == 1
        assert integrity.ocr_count == 1 and integrity.object_count == 1
        assert integrity.missing_images == ()

        # Old-enough rows in an active session are never retention candidates.
        future = datetime.now(timezone.utc) + timedelta(days=2)
        assert repo.list_expired_frames(future, limit=10, session_id=s1) == []
        with sf() as db:
            db.get(Session, s1).status = 'stopped'
            db.commit()
        retention = FrameRetentionService(
            repo, retention_hours=1, batch_size=1, clock=lambda: future,
        )
        assert retention.run(dry_run=True, session_id=s1).matched == 1
        assert store.exists(frame_id)
        assert retention.run(dry_run=False, session_id=s1).deleted == 1
        assert repo.delete_frame(s1,frame_id) is False
        assert repo.get_annotations(s1,frame_id) is None
        assert not store.exists(frame_id)
        assert repo.delete_frame(s1,frame_id) is False
    finally:
        with sf() as db:
            db.query(Session).filter(Session.id.in_([s1, s2])).delete(synchronize_session=False)
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        engine.dispose()


def test_worker_pipeline_persists_selected_frame(tmp_path, monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("Provide TEST_DATABASE_URL for an isolated PostgreSQL test database")
    from sqlalchemy.engine import make_url
    parsed = make_url(url)
    if parsed.drivername != "postgresql+psycopg" or "test" not in (
        parsed.database or ""
    ).lower():
        pytest.fail("TEST_DATABASE_URL must target an isolated psycopg test database")

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from backend.app.models.identity import User, Session
    from vision.selection.frame_selector import QualityFrameSelector
    from vision.storage.image_store import ImageStore
    from vision.storage.models import FrameCandidate
    from vision.storage.orm_models import VisualFrame
    from vision.storage.repository import PostgreSQLFrameRepository
    from vision.worker import VisionWorker

    class FakeSubscriber:
        def __init__(self, session_id, buffer, server_url, participant_identity,
                     room_name, frame_rate_limit):
            self.session_id = session_id
            self.buffer = buffer

        async def connect(self, token):
            pass

        async def disconnect(self):
            pass

        def get_health(self):
            return {
                "connection_state": "connected",
                "session_id": str(self.session_id),
                "room_name": f"visionassist_{self.session_id}",
            }

    monkeypatch.setattr("vision.worker.LiveKitSubscriber", FakeSubscriber)
    engine = create_engine(url, hide_parameters=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    user_id, session_id = uuid4(), uuid4()
    with factory() as db:
        db.add(User(
            id=user_id,
            email=f"pipeline-{user_id}@example.invalid",
            password_hash="synthetic-only",
        ))
        db.flush()
        db.add(Session(
            id=session_id,
            user_id=user_id,
            status="active",
            room_name=f"visionassist_{session_id}",
        ))
        db.commit()

    store = ImageStore(tmp_path / "pipeline-frames")
    repository = PostgreSQLFrameRepository(store, factory)
    settings = SimpleNamespace(
        max_queue_size=3,
        livekit_url="ws://localhost:7880",
        sampling_fps=1.0,
    )
    worker = VisionWorker(
        settings,
        selector=QualityFrameSelector(),
        repository=repository,
    )

    async def scenario():
        await worker.start()
        try:
            await worker.start_session(session_id, "synthetic-token")
            image = np.random.default_rng(42).integers(
                0, 256, (72, 96, 3), dtype=np.uint8
            )
            received_at = datetime.now(timezone.utc)
            await worker.buffer.put(FrameCandidate(
                session_id=session_id,
                received_at=received_at,
                image=image,
                width=96,
                height=72,
                source_participant=f"camera_{session_id}",
                track_sid="camera-track",
            ))
            async with asyncio.timeout(5):
                while worker.frames_persisted != 1:
                    await asyncio.sleep(0.01)
        finally:
            await worker.stop()

    try:
        asyncio.run(scenario())
        frames = repository.list_frames(session_id)
        assert len(frames) == 1
        assert store.exists(frames[0].frame_id)
        with factory() as db:
            row = db.scalar(select(VisualFrame).where(
                VisualFrame.frame_id == frames[0].frame_id
            ))
            assert row.sharpness_score is not None
            assert row.novelty_score == 1
            assert row.information_score is not None
    finally:
        repository.delete_session_frames(session_id)
        with factory() as db:
            db.query(Session).filter(Session.id == session_id).delete()
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        engine.dispose()
