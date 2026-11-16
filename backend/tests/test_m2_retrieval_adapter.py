"""Database-backed adapter tests: current view is anchored on the question
moment and can use its saved image before analysis; memory ranks readable text."""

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


def _frame(db, tmp_path, *, age, status="completed", now, text=None, size=16, color=None):
    import random
    color = color or tuple(random.randrange(256) for _ in range(3))
    frame_id = uuid4()
    captured = now - timedelta(seconds=age)
    Image.frombytes("RGB", (size, size), random.randbytes(size * size * 3)).save(tmp_path / f"{frame_id}.jpg", format="JPEG")
    db.add(VisualFrame(
        frame_id=frame_id, session_id=SESSION_ID, captured_at=captured,
        received_at=captured,
        processed_at=captured + timedelta(seconds=1) if status == "completed" else None,
        image_path=f"{frame_id}.jpg", width=size, height=size,
        processing_status=status,
    ))
    db.flush()
    if text:
        db.add(FrameOCR(
            ocr_id=uuid4(), frame_id=frame_id, text=text,
            normalized_text=text.casefold(), confidence=0.95,
            bounding_box=[0.0, 0.0, 1.0, 1.0],
        ))
    return frame_id


def _request(kind, transcript, anchor):
    return RetrievalRequest(
        session_id=SESSION_ID, kind=kind, transcript=transcript, language="en",
        anchor=anchor, start=anchor - timedelta(minutes=2), end=anchor,
        top_k=5, minimum_score=0.5,
    )


def _db():
    provider = app.dependency_overrides[get_session]
    generator = provider()
    db = next(generator)
    session = db.get(Session, SESSION_ID)
    session.status = "active"
    session.stop_requested_at = None
    return generator, db


def test_current_view_uses_saved_image_while_analysis_is_running(auth_client, tmp_path):
    """Analysis is normally ready within ~1 s; after the wait the saved
    (privacy-redacted) image goes to the visual model instead of failing."""
    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        asked = now - timedelta(seconds=1)
        frame_id = _frame(db, tmp_path, age=1.5, status="processing", now=now)
        db.commit()
        request = _request(IntentKind.CURRENT, "What is this?", asked)
        clock = [now]
        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: clock[0],
        )
        assert adapter._retrieve(request) == ()
        clock[0] = now + timedelta(seconds=max(
            M2RetrievalAdapter.CURRENT_VIEW_ANALYSIS_WAIT_SECONDS,
            M2RetrievalAdapter.CURRENT_VIEW_ANALYSIS_POLL_SECONDS,
        ) + 1)
        evidence = adapter._retrieve(request)
        assert [item.frame_id for item in evidence] == [frame_id]
        assert evidence[0].processing_status == "processing"
    finally:
        generator.close()


def test_current_view_waits_for_analysis_even_when_question_arrives_late(auth_client, tmp_path):
    """Slow speech recognition: the question reaches retrieval 90 s after it
    was spoken. The pending frame of that moment still gets time to be
    analysed (instant answer) before falling back to the visual model."""
    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        asked = now - timedelta(seconds=90)
        frame_id = _frame(db, tmp_path, age=90.5, status="processing", now=now)
        db.commit()
        request = _request(IntentKind.CURRENT, "What is this?", asked)
        clock = [now]
        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: clock[0],
        )
        assert adapter._retrieve(request) == ()
        clock[0] = now + timedelta(seconds=5)
        assert adapter._retrieve(request) == ()
        clock[0] = now + timedelta(seconds=M2RetrievalAdapter.CURRENT_VIEW_ANALYSIS_POLL_SECONDS + 1)
        evidence = adapter._retrieve(request)
        assert [item.frame_id for item in evidence] == [frame_id]
    finally:
        generator.close()


def test_current_view_uses_frame_at_question_time_not_retrieval_time(auth_client, tmp_path):
    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        asked = now - timedelta(seconds=12)          # speech recognition took 12 s
        at_question = _frame(db, tmp_path, age=13, now=now)   # 1 s before asking
        _frame(db, tmp_path, age=1, now=now)                  # camera moved since
        db.commit()
        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: now,
        )
        evidence = adapter._retrieve(_request(IntentKind.CURRENT, "What is this?", asked))
        assert [item.frame_id for item in evidence] == [at_question]
    finally:
        generator.close()


def test_current_view_old_frame_only_after_grace(auth_client, tmp_path):
    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        old = _frame(db, tmp_path, age=30, now=now)
        db.commit()
        request = _request(IntentKind.CURRENT, "What is this?", now)
        waiting = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: now,
        )
        assert waiting._retrieve(request) == ()
        later = now + timedelta(seconds=M2RetrievalAdapter.CURRENT_VIEW_GRACE_SECONDS + 1)
        fallback = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: later,
        )
        assert [item.frame_id for item in fallback._retrieve(request)] == [old]
    finally:
        generator.close()


def test_memory_reading_question_prefers_real_text_over_newest_noise(auth_client, tmp_path):
    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        sign = _frame(db, tmp_path, age=40, now=now, text="ROOM 204")
        _frame(db, tmp_path, age=20, now=now, text="SY SS")      # texture noise
        _frame(db, tmp_path, age=2, now=now)                       # current view
        db.commit()
        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: now,
        )
        evidence = adapter._retrieve(_request(
            IntentKind.HISTORY, "What was written on the sign I passed?", now,
        ))
        assert evidence[0].frame_id == sign
        assert evidence[0].score > evidence[-1].score
    finally:
        generator.close()


def test_waiting_current_view_asks_worker_to_analyse_that_moment(auth_client, tmp_path):
    import json

    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        asked = now - timedelta(seconds=30)            # slow speech recognition
        _frame(db, tmp_path, age=30.5, status="processing", now=now)
        db.commit()
        request = _request(IntentKind.CURRENT, "What is this?", asked)
        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: now,
        )
        assert adapter._retrieve(request) == ()
        files = list(tmp_path.glob(".priority-*"))
        assert len(files) == 1
        data = json.loads(files[0].read_text(encoding="ascii"))
        moment = datetime.fromisoformat(data["moment"])
        assert abs((moment - (now - timedelta(seconds=30.5))).total_seconds()) < 0.01
        assert datetime.fromisoformat(data["expires"]) > now
    finally:
        generator.close()


def test_sign_we_just_saw_beats_unrelated_semantic_matches(auth_client, tmp_path):
    """Reproduces the live failure: "What did the sign we just saw say?" has no
    searchable word, search-by-meaning returned unrelated (painting) frames,
    and the EXIT frames from 3-5 s earlier were ignored."""
    from types import SimpleNamespace

    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        painting = _frame(db, tmp_path, age=300, now=now)
        exit_sign = _frame(db, tmp_path, age=4, now=now, text="EXIT")
        noisy = _frame(db, tmp_path, age=5, now=now, text="EXTT")
        db.flush()
        db.query(FrameOCR).filter(FrameOCR.frame_id == noisy).update({"confidence": 0.6})
        _frame(db, tmp_path, age=0.5, now=now)                 # camera turned away
        db.commit()
        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: now,
        )
        adapter._search = lambda request, window: (SimpleNamespace(
            frame_id=painting, match_signals=("semantic",), retrieval_score=0.4,
            captured_at=now - timedelta(seconds=300), ocr_regions=(), objects=(),
        ),)
        evidence = adapter._retrieve(_request(
            IntentKind.RECENT, "What did the sign we just saw say?", now,
        ))
        assert evidence[0].frame_id == exit_sign

        from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline
        answer = LocalAnswerPipeline._answer_from_ocr(
            "What did the sign we just saw say?", "en", evidence, now)
        assert answer is not None and "EXIT" in answer[0] and "EXTT" not in answer[0]
    finally:
        generator.close()


def test_answer_uses_analysis_that_arrives_after_retrieval(auth_client, tmp_path):
    """Live failure: retrieval handed over a pending frame; YOLO found the
    cup two minutes later but the answer stage had already sent the stale
    snapshot to Qwen ("book"). The answer stage now re-reads the analysis."""
    from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline

    generator, db = _db()
    try:
        now = datetime.now(timezone.utc)
        frame_id = _frame(db, tmp_path, age=1, status="processing", now=now)
        db.commit()
        clock = [now + timedelta(seconds=1)]
        adapter = M2RetrievalAdapter(
            service=_Service(db), image_storage_directory=tmp_path, clock=lambda: clock[0],
        )
        request = _request(IntentKind.CURRENT, "What object is that?", now)
        assert adapter._retrieve(request) == ()                 # still waiting
        clock[0] = now + timedelta(seconds=120)                 # all waits are over
        evidence = adapter._retrieve(request)
        assert evidence[0].frame_id == frame_id and evidence[0].processing_status == "processing"

        # The worker finishes the frame after retrieval selected it.
        row = db.get(VisualFrame, frame_id)
        row.processing_status = "completed"
        row.processed_at = datetime.now(timezone.utc)
        db.add(FrameObject(detection_id=uuid4(), frame_id=frame_id, label="cup",
                           confidence=0.6, bounding_box=[1.0, 1.0, 10.0, 10.0],
                           model_name="test"))
        db.commit()

        pipeline = object.__new__(LocalAnswerPipeline)
        pipeline.model_name, pipeline.model_url, pipeline.model_timeout_seconds = "m", "http://x", 5

        @contextmanager
        def factory():
            yield db

        pipeline.session_factory = factory
        answer, _, source = pipeline._generate_answer("What object is that?", "en", evidence, now)
        assert source == "detector" and "cup" in answer
    finally:
        generator.close()
