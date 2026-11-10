"""Database-backed adapter test: saved camera frames are usable pre-analysis."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from PIL import Image
from backend.app.ai.m2_retrieval_adapter import M2RetrievalAdapter
from backend.app.ai.question_intent import IntentKind
from backend.app.ai.retrieval_contract import RetrievalRequest
from backend.app.main import app
from backend.app.models.identity import Session
from database.session import get_session
from vision.storage.orm_models import (
    FrameOCR, FrameObject, VisualFrame, VisionProcessingEvent,
)

from test_auth_api import SESSION_ID, auth_client


class _Service:
    def __init__(self, db):
        self.db = db

    @contextmanager
    def session_factory(self):
        yield self.db

    @staticmethod
    def _orm():
        return VisualFrame, FrameOCR, FrameObject, VisionProcessingEvent


def test_current_view_reads_saved_processing_frame(auth_client, tmp_path):
    provider = app.dependency_overrides[get_session]
    generator = provider()
    db = next(generator)
    try:
        session = db.get(Session, SESSION_ID)
        session.status = "active"
        session.stop_requested_at = None
        captured = datetime.now(timezone.utc) - timedelta(seconds=15)
        frame_id = uuid4()
        frame_path = tmp_path / f"{frame_id}.jpg"
        Image.new("RGB", (16, 16), "blue").save(frame_path, format="JPEG")
        db.add(VisualFrame(
            frame_id=frame_id,
            session_id=SESSION_ID,
            captured_at=captured,
            received_at=captured,
            image_path=frame_path.name,
            width=16,
            height=16,
            processing_status="processing",
        ))
        db.commit()

        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path,
        )
        anchor = datetime.now(timezone.utc)
        request = RetrievalRequest(
            session_id=SESSION_ID,
            kind=IntentKind.CURRENT,
            transcript="What is in front of me?",
            language="en",
            anchor=anchor,
            start=anchor - timedelta(minutes=2),
            end=anchor,
            top_k=5,
            minimum_score=0.5,
        )
        evidence = adapter._retrieve(request)

        assert len(evidence) == 1
        assert evidence[0].frame_id == frame_id
        assert evidence[0].processing_status == "processing"
        assert evidence[0].processed_at is None
        assert evidence[0].image_bytes == frame_path.read_bytes()
    finally:
        generator.close()


def test_current_view_prefers_completed_frame_for_fast_hints(auth_client, tmp_path):
    provider = app.dependency_overrides[get_session]
    generator = provider()
    db = next(generator)
    try:
        session = db.get(Session, SESSION_ID)
        session.status = "active"
        session.stop_requested_at = None
        now = datetime.now(timezone.utc)
        pending_id, completed_id = uuid4(), uuid4()
        for frame_id, age, status, processed_at in (
            (pending_id, 1, "processing", None),
            (completed_id, 15, "completed", now - timedelta(seconds=2)),
        ):
            captured = now - timedelta(seconds=age)
            Image.new("RGB", (16, 16), "blue").save(
                tmp_path / f"{frame_id}.jpg", format="JPEG",
            )
            db.add(VisualFrame(
                frame_id=frame_id,
                session_id=SESSION_ID,
                captured_at=captured,
                received_at=captured,
                processed_at=processed_at,
                image_path=f"{frame_id}.jpg",
                width=16,
                height=16,
                processing_status=status,
            ))
        db.commit()

        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path,
        )
        request = RetrievalRequest(
            session_id=SESSION_ID,
            kind=IntentKind.CURRENT,
            transcript="What text can you see?",
            language="en",
            anchor=now,
            start=now - timedelta(minutes=2),
            end=now,
            top_k=5,
            minimum_score=0.5,
        )
        evidence = adapter._retrieve(request)
        assert evidence[0].frame_id == completed_id
        assert evidence[0].processing_status == "completed"
        assert any(item.frame_id == pending_id for item in evidence)
    finally:
        generator.close()
