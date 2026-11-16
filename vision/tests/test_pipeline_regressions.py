"""Regressions found by the end-to-end scenario run (Nov 2026).

* OCR/detection must analyse the original pixels, never the privacy-redacted
  copy; redaction is gated on detected people (Haar fires on cups/carpets).
* Capture never waits for analysis: every new view is saved while OCR and
  detection catch up in priority order (current view, then route coverage).
* Returning to a previously seen scene is stored as the current view.
* YOLO-World load failures are permanent per worker (no per-frame retry or
  runtime download) and the CLIP model table is found on ``clip.clip``.
"""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest

from vision.privacy.face_redactor import FaceRedactor
from vision.selection.frame_selector import QualityFrameSelector
from vision.storage.models import DetectionResult, FrameCandidate
from vision.tests.test_processing_pipeline import (
    FakeSubscriber, RecordingRepository, make_candidate, wait_until,
)
from vision.worker import VisionWorker


class FixedCascade:
    """Cascade stand-in that always 'finds' one face-like box."""

    def __init__(self, box):
        self.box = box

    def empty(self):
        return False

    def detectMultiScale(self, *_args, **_kwargs):
        return [self.box]


def textured(seed, shape=(240, 320, 3)):
    return np.random.default_rng(seed).integers(0, 256, shape, dtype=np.uint8)


def test_redaction_without_people_keeps_objects_intact():
    redactor = FaceRedactor(cascades=(FixedCascade((100, 60, 60, 60)),) * 2)
    image = textured(1)
    result = redactor.redact(image, person_boxes=[])
    assert result.faces_redacted == 0
    assert np.array_equal(result.image, image)


def test_redaction_only_inside_detected_person():
    redactor = FaceRedactor(cascades=(FixedCascade((100, 60, 60, 60)),) * 2)
    image = textured(2)
    outside = redactor.redact(image, person_boxes=[(0, 0, 50, 50)])
    assert outside.faces_redacted == 0
    inside = redactor.redact(image, person_boxes=[(80, 40, 200, 230)])
    assert inside.faces_redacted >= 1
    assert not np.array_equal(inside.image, image)


def test_redaction_without_detector_result_is_conservative():
    redactor = FaceRedactor(cascades=(FixedCascade((100, 60, 60, 60)),) * 2)
    assert redactor.redact(textured(3)).faces_redacted >= 1


class RecordingRedactor:
    def __init__(self):
        self.calls = []

    def redact(self, image, *, person_boxes=None):
        self.calls.append(person_boxes)
        return SimpleNamespace(image=np.zeros_like(image), faces_redacted=0)


class RecordingDetector:
    def __init__(self):
        self.seen = []

    def detect(self, image):
        self.seen.append(image.copy())
        return [DetectionResult("person", 0.9, (1, 1, 30, 30), "fake"),
                DetectionResult("cup", 0.8, (40, 10, 70, 50), "fake")]


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setattr("vision.worker.LiveKitSubscriber", FakeSubscriber)
    repository = RecordingRepository()
    settings = SimpleNamespace(max_queue_size=8, livekit_url="ws://localhost:7880",
                               sampling_fps=1.0)
    detector, redactor = RecordingDetector(), RecordingRedactor()
    instance = VisionWorker(settings, selector=QualityFrameSelector(), repository=repository,
                            detector=detector, face_redactor=redactor)
    return instance, repository, detector, redactor


@pytest.mark.asyncio
async def test_detection_reads_original_pixels_and_gates_redaction(worker):
    instance, repository, detector, redactor = worker
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    candidate = make_candidate(session_id, 5)
    await instance.buffer.put(candidate)
    await wait_until(lambda: repository.statuses and repository.statuses[-1][2] == "completed")

    # Analysis decodes the in-memory original (JPEG round trip), never the
    # redacted copy (all zeros here).
    analysed = detector.seen[-1]
    assert analysed.shape == candidate.image.shape and analysed.any()
    assert redactor.calls == [None]                  # conservative before saving
    assert not repository.saved[0][0].image.any()    # stored copy redacted
    assert [o.label for o in repository.objects] == ["person", "cup"]
    await instance.stop()


class SlowDetector(RecordingDetector):
    """CPU-like analysis cost: much slower than the camera."""

    def detect(self, image):
        import time

        time.sleep(0.15)
        return super().detect(image)


@pytest.mark.asyncio
async def test_walking_every_new_view_is_saved_even_while_analysis_lags(monkeypatch):
    monkeypatch.setattr("vision.worker.LiveKitSubscriber", FakeSubscriber)
    repository = RecordingRepository()
    settings = SimpleNamespace(max_queue_size=60, livekit_url="ws://localhost:7880",
                               sampling_fps=6.0)
    instance = VisionWorker(
        settings, repository=repository, detector=SlowDetector(),
        face_redactor=RecordingRedactor(),
        selector=QualityFrameSelector(max_evaluation_fps=10, max_retained_fps=10,
                                      refresh_seconds=4),
    )
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    start = datetime.now(timezone.utc)
    # 12 different views, 1/6 s apart: walking past things quickly.
    for index in range(12):
        await instance.buffer.put(make_candidate(
            session_id, 200 + index, start + timedelta(seconds=index / 6),
        ))
    # The capture stage never waits for the (slow) model thread: all 12
    # views are checked and kept while the models are still busy.
    await wait_until(lambda: instance.frames_selected == 12, timeout=1.5)
    await wait_until(lambda: len(repository.saved) == 12, timeout=8)
    await wait_until(lambda: sum(s[2] == "completed" for s in repository.statuses) == 12, timeout=8)
    await instance.stop()


def test_analysis_priority_current_view_then_route_coverage():
    instance = VisionWorker(SimpleNamespace(max_queue_size=4, livekit_url="ws://x",
                                            sampling_fps=6.0))
    session_id = uuid4()
    base = datetime(2026, 11, 16, 12, 0, 0, tzinfo=timezone.utc)

    def item(seconds, score=1.0):
        return {"frame_id": uuid4(), "session_id": session_id,
                "captured_at": base + timedelta(seconds=seconds), "score": score}

    route = [item(0.1, 1), item(0.5, 9), item(1.2, 2), item(1.4, 1), item(2.1, 5), item(9.0, 1)]
    for entry in route:
        instance._enqueue_analysis(entry)
    order = []
    while True:
        chosen = instance._take_analysis_item()
        if chosen is None:
            break
        order.append(chosen)
        instance._analysed_buckets.add(instance._bucket(chosen))
        latest = instance._latest_analysed_capture
        if latest is None or chosen["captured_at"] > latest:
            instance._latest_analysed_capture = chosen["captured_at"]
    assert order[0] is route[5]                       # current view first
    assert order[1:4] == [route[1], route[2], route[4]]   # best frame of each second
    assert set(map(id, order[4:])) == {id(route[0]), id(route[3])}  # then the rest


def test_returning_to_an_earlier_scene_is_kept_immediately():
    selector = QualityFrameSelector(refresh_seconds=60)
    session_id = uuid4()
    start = datetime.now(timezone.utc)
    scene_a, scene_b = textured(20, (64, 80, 3)), textured(21, (64, 80, 3))

    def frame(image, seconds):
        return FrameCandidate(session_id=session_id, received_at=start + timedelta(seconds=seconds),
                              image=image, width=80, height=64,
                              source_participant=f"camera_{session_id}", track_sid="t")

    assert selector.select(frame(scene_a, 0)) is not None
    assert selector.select(frame(scene_b, 2)) is not None
    assert selector.select(frame(scene_a, 4)) is not None   # back to A: new current view
    assert selector.select(frame(scene_a, 6)) is None       # held view: duplicate


def test_yolo_world_load_failure_is_not_retried_per_frame(tmp_path):
    from vision.detection.open_vocabulary_detector import YOLOWorldDetector

    detector = YOLOWorldDetector(checkpoint=tmp_path / "missing.pt")
    with pytest.raises(RuntimeError) as first:
        detector._load()
    (tmp_path / "missing.pt").write_bytes(b"later")
    with pytest.raises(RuntimeError) as second:
        detector._load()
    assert second.value is first.value


def test_corrupt_clip_checkpoint_is_rejected(tmp_path):
    from vision.detection.open_vocabulary_detector import YOLOWorldDetector

    truncated = tmp_path / "ViT-B-32.pt"
    truncated.write_bytes(b"partial download")
    url = "https://example/clip/models/" + "0" * 64 + "/ViT-B-32.pt"
    with pytest.raises(RuntimeError, match="incomplete or corrupt"):
        YOLOWorldDetector._verify_clip_checkpoint(truncated, url)


def _walk_frame(selector, session_id, image, at):
    return selector.evaluate(FrameCandidate(
        session_id=session_id, received_at=at, image=image, width=image.shape[1],
        height=image.shape[0], source_participant=f"camera_{session_id}", track_sid="t"))


def test_glimpse_of_a_sign_for_a_fraction_of_a_second_is_kept():
    selector = QualityFrameSelector(max_evaluation_fps=10, max_retained_fps=10, refresh_seconds=4)
    session_id, t0 = uuid4(), datetime.now(timezone.utc)
    corridor, sign = textured(30, (96, 128, 3)), textured(31, (96, 128, 3))
    assert _walk_frame(selector, session_id, corridor, t0).selected
    # The sign is in view for a single sampled frame (~170 ms).
    assert _walk_frame(selector, session_id, sign, t0 + timedelta(milliseconds=170)).selected
    assert _walk_frame(selector, session_id, corridor, t0 + timedelta(milliseconds=340)).selected


def test_pointing_keeps_the_sharper_copy_after_a_blurry_first_frame():
    import cv2

    selector = QualityFrameSelector(max_evaluation_fps=10, max_retained_fps=10, refresh_seconds=4)
    session_id, t0 = uuid4(), datetime.now(timezone.utc)
    sign = textured(40, (96, 128, 3))
    blurry = cv2.GaussianBlur(sign, (0, 0), 1.2)
    first = _walk_frame(selector, session_id, blurry, t0)
    assert first.selected                                   # better than nothing
    sharp = _walk_frame(selector, session_id, sign, t0 + timedelta(milliseconds=200))
    assert sharp.selected and sharp.sharpness > first.sharpness * 1.5


def test_standing_still_does_not_flood_storage():
    selector = QualityFrameSelector(max_evaluation_fps=10, max_retained_fps=10, refresh_seconds=4)
    session_id, t0 = uuid4(), datetime.now(timezone.utc)
    view = textured(50, (96, 128, 3))
    kept = sum(bool(_walk_frame(selector, session_id, view.copy(),
                                t0 + timedelta(seconds=i / 6)).selected) for i in range(60))
    assert kept == 3          # 10 s held: first frame + one refresh every 4 s


class FakeStore:
    def __init__(self):
        self.replaced = {}

    def replace(self, frame_id, image):
        self.replaced[frame_id] = image


def test_stored_copy_is_re_redacted_with_detected_people(monkeypatch):
    redactor = FaceRedactor(cascades=(FixedCascade((100, 60, 60, 60)),) * 2)
    repository = SimpleNamespace(image_store=FakeStore())
    instance = VisionWorker(SimpleNamespace(max_queue_size=4, livekit_url="ws://x", sampling_fps=6.0),
                            repository=repository, face_redactor=redactor)
    image = textured(60)
    frame_id = uuid4()
    item = {"frame_id": frame_id, "faces_at_capture": 1, "jpeg": instance._encode(image)}
    # A cascade false positive (a cup): no person detected -> restored.
    instance._refine_redaction(item, [DetectionResult("cup", 0.9, (90, 50, 170, 130), "fake")])
    restored = repository.image_store.replaced[frame_id]
    assert np.abs(restored.astype(int) - instance._decode(item["jpeg"]).astype(int)).max() == 0
    # A real person: the face stays pixelated.
    instance._refine_redaction(item, [DetectionResult("person", 0.9, (80, 40, 200, 230), "fake")])
    assert not np.array_equal(repository.image_store.replaced[frame_id], instance._decode(item["jpeg"]))


def test_waiting_question_moment_is_analysed_first(tmp_path):
    """The API asks for the frame of a waiting question's moment; the worker
    analyses it next instead of the newest frame or the oldest backlog."""
    import json

    instance = VisionWorker(SimpleNamespace(max_queue_size=4, livekit_url="ws://x",
                                            sampling_fps=6.0, image_storage_directory=tmp_path))
    session_id = uuid4()
    instance.session_id = session_id
    base = datetime.now(timezone.utc) - timedelta(seconds=60)

    def item(seconds, score=1.0):
        return {"frame_id": uuid4(), "session_id": session_id,
                "captured_at": base + timedelta(seconds=seconds), "score": score}

    backlog = [item(s, 5.0) for s in range(0, 40)]
    asked = item(20.3, 8.0)
    backlog.insert(21, asked)
    for entry in backlog:
        instance._enqueue_analysis(entry)
    (tmp_path / f".priority-{session_id}").write_text(json.dumps({
        "moment": (base + timedelta(seconds=20.3)).isoformat(),
        "expires": (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat(),
    }), encoding="ascii")
    assert instance._take_analysis_item() is asked
    # One frame of that moment is enough: then normal order resumes.
    nxt = instance._take_analysis_item()
    assert abs((nxt["captured_at"] - asked["captured_at"]).total_seconds()) > 1.0


def test_expired_priority_request_is_ignored(tmp_path):
    import json

    instance = VisionWorker(SimpleNamespace(max_queue_size=4, livekit_url="ws://x",
                                            sampling_fps=6.0, image_storage_directory=tmp_path))
    session_id = uuid4()
    instance.session_id = session_id
    base = datetime.now(timezone.utc) - timedelta(seconds=60)
    old = {"frame_id": uuid4(), "session_id": session_id, "captured_at": base, "score": 1.0}
    newest = {"frame_id": uuid4(), "session_id": session_id,
              "captured_at": base + timedelta(seconds=30), "score": 1.0}
    instance._enqueue_analysis(old)
    instance._enqueue_analysis(newest)
    (tmp_path / f".priority-{session_id}").write_text(json.dumps({
        "moment": base.isoformat(),
        "expires": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),
    }), encoding="ascii")
    assert instance._take_analysis_item() is newest


def test_session_reuses_the_prewarmed_analyser(monkeypatch):
    from vision.analysis import analyzer_process

    started = []

    class FakeClient:
        status = {"state": "ready"}

        def __init__(self, **kwargs):
            pass

        def start(self):
            started.append(self)
            return dict(self.status)

        def close(self):
            pass

    monkeypatch.setattr(analyzer_process, "AnalyzerClient", FakeClient)
    monkeypatch.setattr(analyzer_process, "_PREWARMED", None)
    client = analyzer_process.prewarm()
    import time as _t
    for _ in range(50):
        if started:
            break
        _t.sleep(0.01)
    assert started == [client]
    assert analyzer_process.take_prewarmed() is client
    assert analyzer_process.take_prewarmed() is None


@pytest.mark.asyncio
async def test_frames_wait_for_a_restarting_analyser_instead_of_failing(worker):
    """A slow/failed model load used to mark every queued frame "failed"
    (218 of 248 in one session). Frames now wait and are analysed later."""
    from vision.analysis.analyzer_process import AnalyzerUnavailable

    instance, repository, detector, redactor = worker
    instance.ANALYSIS_RETRY_DELAY = 0.02
    calls = {"n": 0}

    class FlakyAnalyzer:
        status = {"state": "restarting"}
        restarts = 1

        def analyse(self, jpeg, timeout=None):
            calls["n"] += 1
            if calls["n"] <= 4:
                raise AnalyzerUnavailable("Analysis process is restarting")
            return instance._run_models_in_process(jpeg)

        def close(self):
            pass

    instance._analyzer = FlakyAnalyzer()
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    await instance.buffer.put(make_candidate(session_id, 5))
    await wait_until(lambda: repository.statuses and repository.statuses[-1][2] == "completed")
    states = [status for _, _, status in repository.statuses]
    assert "failed" not in states
    assert states.count("pending") == 4                 # handed back four times
    assert instance.get_health()["analysis_retries"] == 4
    await instance.stop()


@pytest.mark.asyncio
async def test_frame_that_times_out_on_a_working_analyser_is_failed(worker):
    from vision.analysis.analyzer_process import AnalyzerTimeout

    instance, repository, detector, redactor = worker
    instance.ANALYSIS_RETRY_DELAY = 0.02

    class StuckAnalyzer:
        status = {"state": "ready"}
        restarts = 0

        def analyse(self, jpeg, timeout=None):
            raise AnalyzerTimeout("Analysis analyse timed out")

        def close(self):
            pass

    instance._analyzer = StuckAnalyzer()
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    await instance.buffer.put(make_candidate(session_id, 5))
    await wait_until(lambda: repository.statuses and repository.statuses[-1][2] == "failed")
    assert [s for _, _, s in repository.statuses].count("pending") == 1   # one retry
    await instance.stop()


@pytest.mark.asyncio
async def test_identical_still_view_reuses_analysis_but_new_view_is_analysed(worker):
    """A phone held still saves a refresh frame every ~2 s; the identical
    view reuses the previous OCR/detection instead of queueing more work."""
    instance, repository, detector, redactor = worker
    session_id = uuid4()
    await instance.start()
    await instance.start_session(session_id, "synthetic-token")
    base = datetime.now(timezone.utc)
    still = make_candidate(session_id, 5, received_at=base)
    await instance.buffer.put(still)
    await wait_until(lambda: len([s for s in repository.statuses if s[2] == "completed"]) == 1)
    first_at = repository.saved[0][0].captured_at
    same = replace(still, image=still.image.copy())
    instance._enqueue_analysis({
        "frame_id": uuid4(), "session_id": session_id,
        "captured_at": first_at + timedelta(seconds=2.5),
        "width": 80, "height": 64, "score": 1.0, "faces_at_capture": 0,
        "jpeg": instance._encode(same.image), "thumb": instance._thumbnail(same.image),
    })
    await wait_until(lambda: len([s for s in repository.statuses if s[2] == "completed"]) == 2)
    assert len(detector.seen) == 1 and instance.analyses_reused == 1
    assert [o.label for o in repository.objects].count("cup") == 2   # results stored for both

    different = make_candidate(session_id, 9)
    instance._enqueue_analysis({
        "frame_id": uuid4(), "session_id": session_id,
        "captured_at": first_at + timedelta(seconds=3), "width": 80, "height": 64, "score": 1.0,
        "faces_at_capture": 0, "jpeg": instance._encode(different.image),
        "thumb": instance._thumbnail(different.image),
    })
    await wait_until(lambda: len([s for s in repository.statuses if s[2] == "completed"]) == 3)
    assert len(detector.seen) == 2                       # a new view is analysed for real
    await instance.stop()
