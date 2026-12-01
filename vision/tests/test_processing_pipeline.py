import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest

from vision.selection.frame_selector import QualityFrameSelector
from vision.storage.models import DetectionResult, FrameCandidate, FrameRecord, OCRResult
from vision.worker import VisionWorker


class FakeSubscriber:
    def __init__(self, session_id, buffer, server_url, participant_identity,
                 room_name, frame_rate_limit):
        self.session_id = session_id
        self.buffer = buffer
        self.room_name = room_name
        self.connected = False

    async def connect(self, token):
        self.connected = True

    async def disconnect(self):
        self.connected = False

    def get_health(self):
        return {
            "connection_state": "connected" if self.connected else "disconnected",
            "session_id": str(self.session_id),
            "room_name": self.room_name,
            "publisher_identity": f"camera_{self.session_id}",
            "track_sid": "camera-track",
            "frames_received": 1,
            "frames_dropped": self.buffer.dropped_frames,
            "queue_depth": self.buffer.size,
            "last_received_at": datetime.now(timezone.utc).isoformat(),
            "last_error_category": None,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }


class RecordingRepository:
    def __init__(self):
        self.saved = []
        self.fail = False
        self.statuses = []
        self.ocr = []
        self.objects = []
        self.embeddings = []

    def save_selected(self, selected, received_at):
        if self.fail:
            raise RuntimeError("synthetic persistence failure")
        self.saved.append((selected, received_at))
        return FrameRecord(
            frame_id=selected.frame_id,
            session_id=selected.session_id,
            captured_at=selected.captured_at,
            image_path=f"{selected.frame_id}.jpg",
            width=selected.image.shape[1],
            height=selected.image.shape[0],
            processing_status="pending",
        )

    def set_status(self, session_id, frame_id, status):
        self.statuses.append((session_id, frame_id, status))
        return True

    def add_ocr(self, session_id, frame_id, items):
        self.ocr.extend(items)
        return True

    def add_objects(self, session_id, frame_id, items):
        self.objects.extend(items)
        return True

    def set_embedding(self, session_id, frame_id, vector, **kwargs):
        self.embeddings.append((session_id, frame_id, vector, kwargs))
        return True


def make_candidate(session_id, seed, received_at=None):
    rng = np.random.default_rng(seed)
    image = rng.integers(0, 256, (64, 80, 3), dtype=np.uint8)
    return FrameCandidate(
        session_id=session_id,
        received_at=received_at or datetime.now(timezone.utc),
        image=image,
        width=80,
        height=64,
        source_participant=f"camera_{session_id}",
        track_sid="camera-track",
    )


async def wait_until(predicate, timeout=2):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setattr("vision.worker.LiveKitSubscriber", FakeSubscriber)
    repository = RecordingRepository()
    settings = SimpleNamespace(
        max_queue_size=3,
        livekit_url="ws://localhost:7880",
        sampling_fps=1.0,
    )
    instance = VisionWorker(
        settings,
        selector=QualityFrameSelector(),
        repository=repository,
    )
    return instance, repository


@pytest.mark.asyncio
async def test_worker_selects_persists_and_reports_real_health(worker):
    instance, repository = worker
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")

    frame = make_candidate(session_id, 1)
    await instance.buffer.put(frame)
    await wait_until(lambda: instance.last_processed_at is not None)

    health = instance.get_health()
    assert health["frames_evaluated"] == 1
    assert health["frames_selected"] == 1
    assert health["frames_persisted"] == 1
    assert health["processing_failures"] == 0
    assert health["last_processed_at"] is not None
    assert repository.saved[0][1] == frame.received_at

    await instance.stop()
    assert instance.buffer.is_closed
    assert instance._processing_task is None


@pytest.mark.asyncio
async def test_worker_suppresses_duplicate_frames(worker):
    instance, repository = worker
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")

    first = make_candidate(session_id, 2)
    duplicate = FrameCandidate(
        session_id=session_id,
        received_at=datetime.now(timezone.utc),
        image=first.image.copy(),
        width=first.width,
        height=first.height,
        source_participant=first.source_participant,
        track_sid=first.track_sid,
    )
    await instance.buffer.put(first)
    await instance.buffer.put(duplicate)
    await wait_until(lambda: instance.frames_evaluated == 2)
    # Saving runs after the capture check, on the model thread.
    await wait_until(lambda: instance.frames_persisted == 1)
    await asyncio.sleep(0.1)

    assert len(repository.saved) == 1
    assert instance.frames_selected == 1
    assert instance.frames_persisted == 1
    await instance.stop()


@pytest.mark.asyncio
async def test_persistence_failure_is_reported_and_next_frame_recovers(worker):
    instance, repository = worker
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")

    repository.fail = True
    moment = datetime.now(timezone.utc)
    await instance.buffer.put(make_candidate(session_id, 3, moment))
    await wait_until(lambda: instance.processing_failures == 1)
    assert instance.get_health()["processing_state"] == "degraded"
    assert instance.frames_persisted == 0

    repository.fail = False
    await instance.buffer.put(make_candidate(session_id, 4, moment + timedelta(seconds=1)))
    await wait_until(lambda: instance.last_processed_at is not None)
    health = instance.get_health()
    assert health["processing_state"] == "running"
    assert health["last_processing_error_category"] is None
    await instance.stop()


@pytest.mark.asyncio
async def test_frame_is_not_persisted_when_privacy_redaction_fails(worker):
    instance, repository = worker

    class FailingRedactor:
        def redact(self, _image):
            raise RuntimeError("redactor unavailable")

    instance.face_redactor = FailingRedactor()
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    await instance.buffer.put(make_candidate(session_id, 35))
    await wait_until(lambda: instance.face_redaction_failures == 1)

    assert not repository.saved
    assert instance.frames_persisted == 0
    assert instance.get_health()["face_redaction_failures"] == 1
    await instance.stop()


@pytest.mark.asyncio
async def test_worker_persists_ocr_and_detections_for_each_selected_frame(worker):
    instance, repository = worker
    instance.ocr_service = type("OCR", (), {
        "recognize": lambda _, __: [OCRResult("EXIT", "exit", .99, (1, 1, 20, 20), "en")]
    })()
    instance.detector = type("Detector", (), {
        "detect": lambda _, __: [DetectionResult("chair", .88, (2, 2, 30, 30), "YOLOX-Nano COCO")]
    })()
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")

    await instance.buffer.put(make_candidate(session_id, 5))
    await wait_until(lambda: repository.statuses and repository.statuses[-1][2] == "completed")

    assert repository.ocr[0].normalized_text == "exit"
    assert repository.objects[0].label == "chair"
    assert [status for _, _, status in repository.statuses] == ["processing", "completed"]
    await instance.stop()


@pytest.mark.asyncio
async def test_detector_failure_keeps_ocr_and_marks_frame_failed(worker):
    instance, repository = worker
    instance.ocr_service = type("OCR", (), {
        "recognize": lambda _, __: [OCRResult("EXIT", "exit", .99, (1, 1, 20, 20), "en")]
    })()
    instance.detector = type("Detector", (), {
        "detect": lambda _, __: (_ for _ in ()).throw(RuntimeError("detector unavailable"))
    })()
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")

    await instance.buffer.put(make_candidate(session_id, 6))
    await wait_until(lambda: repository.statuses and repository.statuses[-1][2] == "failed")

    assert repository.ocr[0].text == "EXIT"
    assert not repository.objects
    assert instance.detection_processing_failures == 1
    assert instance.processing_failures == 1
    await instance.stop()


@pytest.mark.asyncio
async def test_embedding_runs_after_real_metadata_persistence_without_blocking_frame(worker):
    instance, repository = worker
    instance.ocr_service = type("OCR", (), {
        "recognize": lambda _, __: [OCRResult("Entrée", "entrée", .99, (1, 1, 20, 20), "fr")]
    })()
    instance.detector = type("Detector", (), {
        "detect": lambda _, __: [DetectionResult("door", .88, (2, 2, 30, 30), "YOLOX-Nano COCO")]
    })()

    calls = []

    class Embeddings:
        def index_observation(self, repo, session_id, frame_id, ocr, objects):
            calls.append((repo, session_id, frame_id, list(ocr), list(objects)))
            return SimpleNamespace(latency_ms=4.5)

    instance.embedding_service = Embeddings()
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    await instance.buffer.put(make_candidate(session_id, 7))
    await wait_until(
        lambda: instance.embeddings_generated == 1
        and repository.statuses[-1][2] == "completed"
    )

    assert calls[0][1:3] == (session_id, repository.saved[0][0].frame_id)
    assert calls[0][3][0].text == "Entrée"
    assert calls[0][4][0].label == "door"
    assert instance.get_health()["last_embedding_latency_ms"] == 4.5
    assert repository.statuses[-1][2] == "completed"
    await instance.stop()


@pytest.mark.asyncio
async def test_embedding_failure_preserves_processed_evidence(worker):
    instance, repository = worker
    instance.ocr_service = type("OCR", (), {
        "recognize": lambda _, __: [OCRResult("EXIT", "exit", .99, (1, 1, 20, 20), "en")]
    })()
    instance.embedding_service = type("Embeddings", (), {
        "index_observation": lambda *_: (_ for _ in ()).throw(RuntimeError("model unavailable"))
    })()
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    await instance.buffer.put(make_candidate(session_id, 8))
    await wait_until(
        lambda: instance.embedding_processing_failures == 1
        and repository.statuses[-1][2] == "completed"
    )

    assert repository.ocr[0].text == "EXIT"
    assert repository.statuses[-1][2] == "completed"
    assert instance.get_health()["processing_state"] == "degraded"
    await instance.stop()
