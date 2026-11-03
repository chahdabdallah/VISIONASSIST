"""Real PostgreSQL integration checks, opt-in via TEST_DATABASE_URL.

Only run against an explicitly named isolated test DB; never production.
"""
import os
from datetime import datetime, timezone, timedelta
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
        assert repo.delete_frame(s1,frame_id) is True
        assert repo.delete_frame(s1,frame_id) is False
        assert not store.exists(frame_id)
    finally:
        with sf() as db:
            db.query(Session).filter(Session.id.in_([s1, s2])).delete(synchronize_session=False)
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        engine.dispose()
