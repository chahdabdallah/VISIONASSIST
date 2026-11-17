"""Trusted, session-scoped ingestion worker (no public API or token creation)."""
import asyncio
import logging
import threading
import time
from dataclasses import replace
from types import SimpleNamespace
from collections import deque
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID

from vision.config.settings import VisionSettings, configure_logging
from vision.ingestion.frame_buffer import FrameBuffer
from vision.ingestion.livekit_subscriber import LiveKitSubscriber

logger = logging.getLogger(__name__)


class WorkerState(str, Enum):
    CREATED = "created"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"


class VisionWorker:
    def __init__(self, settings: VisionSettings, *, selector=None, repository=None,
                 ocr_service=None, detector=None, embedding_service=None,
                 face_redactor=None, person_detector=None):
        self.settings = settings
        self.buffer = FrameBuffer(settings.max_queue_size)
        self.selector = selector
        self.repository = repository
        self.ocr_service = ocr_service
        self.detector = detector
        self.embedding_service = embedding_service
        self.face_redactor = face_redactor
        self.state = WorkerState.CREATED
        self._shutdown_event = asyncio.Event()
        self._session_lock = asyncio.Lock()
        self.subscriber = None
        self.session_id = None
        self._start_task = None
        self._processing_task = None
        self._embedding_tasks = set()
        self._capture_task = None
        self.person_detector = person_detector
        self._analyzer = None
        self._analyzer_task = None
        self._last_evaluated_at = None
        self._progress_written = 0.0
        self._saving = False
        self._monitor_task = None
        self._persist_task = None
        self._persist_items = deque()
        self._persist_ready = asyncio.Event()
        self._capture_done = False
        self.persist_dropped = 0
        self._analysis_items = []
        self._analysis_ready = asyncio.Event()
        self._analysis_closed = False
        self._analysed_buckets = set()
        self._latest_analysed_capture = None
        self.frames_analysed = 0
        self.analysis_dropped = 0
        self.analysis_retries = 0
        self.analyses_reused = 0
        self._recent_analyses = deque(maxlen=12)
        self.last_frame_size = (0, 0)
        self.processing_state = "idle"
        self.frames_evaluated = 0
        self.frames_selected = 0
        self.frames_persisted = 0
        self.faces_redacted = 0
        self.face_redaction_failures = 0
        self.processing_failures = 0
        self.ocr_processing_failures = 0
        self.detection_processing_failures = 0
        self.embedding_processing_failures = 0
        self.embeddings_generated = 0
        self.last_embedding_latency_ms = None
        self.last_stage_timings_ms = {}
        self.last_enhancement = None
        self.last_processed_at = None
        self.last_processing_error_category = None

    def _ensure_selector(self):
        if self.selector is None:
            from vision.selection.frame_selector import QualityFrameSelector

            self.selector = QualityFrameSelector(
                min_sharpness=getattr(
                    self.settings, "selection_min_sharpness", 40.0
                ),
                min_novelty=getattr(
                    self.settings, "selection_min_novelty", 0.06
                ),
                min_information=getattr(
                    self.settings, "selection_min_information", 0.15
                ),
                max_evaluation_fps=getattr(
                    self.settings, "selection_max_evaluation_fps", 10.0
                ),
                max_retained_fps=getattr(
                    self.settings, "selection_max_retained_fps", 10.0
                ),
                refresh_seconds=getattr(
                    self.settings, "selection_refresh_seconds", 2.0
                ),
                history_size=getattr(
                    self.settings, "selection_history_size", 20
                ),
            )
        return self.selector

    def _ensure_face_redactor(self):
        if self.face_redactor is None:
            from vision.privacy.face_redactor import FaceRedactor

            self.face_redactor = FaceRedactor()
        return self.face_redactor

    def _ensure_repository(self):
        if self.repository is None:
            from vision.storage.image_store import ImageStore
            from vision.storage.repository import PostgreSQLFrameRepository

            directory = getattr(self.settings, "image_storage_directory", None)
            if directory is None:
                raise RuntimeError("Image storage directory is not configured")
            self.repository = PostgreSQLFrameRepository(ImageStore(directory))
        return self.repository

    def _ensure_ocr(self):
        if self.ocr_service is None and getattr(self.settings, "ocr_enabled", False):
            from vision.ocr.ocr_service import PaddleOCRService
            self.ocr_service = PaddleOCRService(
                languages=getattr(self.settings, "ocr_languages", ("en", "fr")),
                min_confidence=getattr(self.settings, "ocr_min_confidence", 0.0),
                model_directory=getattr(self.settings, "ocr_model_directory", None),
            )
        return self.ocr_service

    def _ensure_detector(self):
        if self.detector is None and getattr(self.settings, "detection_enabled", False):
            from vision.detection.object_detector import YOLOXObjectDetector
            confidence = getattr(self.settings, "detection_confidence", 0.4)
            backend = getattr(self.settings, "detection_backend", "yolox")
            if backend == "yolox":
                self.detector = YOLOXObjectDetector(
                    checkpoint=self.settings.yolox_checkpoint, confidence=confidence,
                )
            else:
                from vision.detection.open_vocabulary_detector import (
                    DEFAULT_ACCESSIBILITY_CLASSES, YOLOWorldDetector,
                )
                classes = getattr(self.settings, "open_vocabulary_classes", ())
                open_detector = YOLOWorldDetector(
                    checkpoint=self.settings.yolo_world_checkpoint,
                    classes=classes or DEFAULT_ACCESSIBILITY_CLASSES,
                    confidence=confidence,
                )
                if backend == "open_vocabulary":
                    self.detector = open_detector
                else:
                    from vision.detection.hybrid_detector import HybridAccessibilityDetector
                    self.detector = HybridAccessibilityDetector(
                        YOLOXObjectDetector(
                            checkpoint=self.settings.yolox_checkpoint, confidence=confidence,
                        ),
                        open_detector,
                    )
        return self.detector

    def _analysis_image(self, image):
        if not getattr(self.settings, "enhancement_enabled", False):
            return image
        try:
            from vision.enhancement.image_enhancer import OpenCVImageEnhancer

            if not hasattr(self, "image_enhancer"):
                self.image_enhancer = OpenCVImageEnhancer()
            result = self.image_enhancer.enhance_with_metadata(image)
            self.last_enhancement = {
                "applied": result.applied,
                "method": result.method,
                "mean_luminance": round(result.mean_luminance, 2),
                "luminance_contrast": round(result.luminance_contrast, 2),
            }
            return result.image
        except Exception as exc:
            # Enhancement is an optional aid. A failure must never discard a
            # valid frame or prevent the primary OCR/detector from running.
            logger.warning(
                "Conditional image enhancement skipped: %s", type(exc).__name__,
            )
            self.last_enhancement = {"applied": False, "method": "fallback-original",
                                     "error_category": type(exc).__name__}
            return image

    def _ensure_embeddings(self):
        if self.embedding_service is None and getattr(self.settings, "embedding_enabled", False):
            from vision.embeddings.embedding_service import (
                EmbeddingModelSpec,
                SentenceTransformerEmbeddingService,
            )
            model_path = getattr(self.settings, "embedding_model_path", None)
            spec = EmbeddingModelSpec(
                identifier=str(model_path or self.settings.embedding_model),
                revision=self.settings.embedding_model_revision,
                device=getattr(self.settings, "embedding_device", "cpu"),
                local_files_only=getattr(self.settings, "embedding_local_files_only", True),
            )
            loader = None
            if self._use_analyzer():
                from vision.analysis.analyzer_process import RemoteEncoder

                client = self._analyzer
                loader = lambda _spec: RemoteEncoder(client)   # noqa: E731
            self.embedding_service = SentenceTransformerEmbeddingService(
                spec, model_loader=loader,
            )
        return self.embedding_service

    # ------------------------------------------------------------------
    # Pipeline (all stages are asyncio tasks; nothing heavy runs on the
    # event loop and no ML library is imported into this process unless a
    # service was injected):
    #
    #   capture   every sampled frame: quality/duplicate check (ms)
    #   save      privacy redaction (OpenCV) + JPEG/DB write, oldest first
    #   analyse   OCR + objects in the separate analysis process, priority:
    #             current view first, then one frame per second of the
    #             route, then everything else. Nothing that was saved is
    #             lost: unanalysed frames stay as pending evidence.
    # ------------------------------------------------------------------
    MAX_ANALYSIS_BACKLOG = 600          # ~90 MB of in-memory JPEGs at 720p
    MAX_PERSIST_BACKLOG = 300
    CURRENT_VIEW_STALE_SECONDS = 2.0
    ANALYSIS_JOB_TIMEOUT = 60.0
    # A busy laptop once needed >300 s to load PaddleOCR; frames now wait
    # for the analyser instead of failing, so allow a generous first load.
    ANALYSIS_LOAD_TIMEOUT = 600.0

    def _use_analyzer(self):
        """Real deployments analyse out of process; tests inject services."""
        return self._analyzer is not None

    def _start_analyzer(self):
        if self._analyzer is not None or self._analyzer_task is not None:
            return
        # Injected services (tests, custom deployments) run in-process.
        if self.ocr_service is not None or self.detector is not None:
            return
        wants_models = (
            getattr(self.settings, "ocr_enabled", False)
            or getattr(self.settings, "detection_enabled", False)
        )
        if not wants_models or getattr(self.settings, "in_process_analysis", False):
            return
        from vision.analysis.analyzer_process import AnalyzerClient, take_prewarmed

        # A spare worker process starts loading the models before any session
        # exists; reuse that analyser (start() then just waits for it).
        self._analyzer = take_prewarmed() or AnalyzerClient(
            job_timeout=self.ANALYSIS_JOB_TIMEOUT, load_timeout=self.ANALYSIS_LOAD_TIMEOUT,
        )
        # Models load in the background while LiveKit connects and frames are
        # already being captured and saved.
        self._analyzer_task = asyncio.ensure_future(asyncio.to_thread(self._analyzer.start))
        self._analyzer_task.add_done_callback(self._analyzer_started)

    def _analyzer_started(self, task):
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            self.last_processing_error_category = type(error).__name__
            logger.error("Analysis process failed to start: %s", error)

    def _publish_progress(self, force=False):
        """Tell the API "every camera frame up to T is saved".

        A small file next to the frames (session-scoped, no image data). The
        current-view search waits until T reaches the question time, so it
        never describes the previous scene while saving is catching up.
        """
        at = self._last_evaluated_at
        session_id = self.session_id
        if at is None or session_id is None:
            return
        now = time.monotonic()
        if not force and now - self._progress_written < 0.25:
            return
        self._progress_written = now
        directory = getattr(self.settings, "image_storage_directory", None)
        if directory is None:
            return
        try:
            import os
            from pathlib import Path

            import json

            analysis = "in_process"
            if self._analyzer is not None:
                analysis = self._analyzer.status.get("state", "loading")
            path = Path(directory) / f".progress-{session_id}"
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps({
                "saved_until": at.isoformat(), "analysis": analysis,
            }), encoding="ascii")
            os.replace(temporary, path)
        except OSError:
            pass

    @staticmethod
    def _encode(image):
        import cv2

        ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise RuntimeError("Could not buffer frame for analysis")
        return data.tobytes()

    @staticmethod
    def _decode(data):
        import cv2
        import numpy as np

        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise RuntimeError("Buffered analysis frame is unreadable")
        return image

    # ---------------------------------------------------------------- capture
    async def _capture_frames(self):
        try:
            while True:
                try:
                    candidate = await self.buffer.get()
                except RuntimeError:
                    if self.buffer.is_closed:
                        break
                    raise
                try:
                    stage_started = time.perf_counter()
                    selected = await asyncio.to_thread(self._ensure_selector().select, candidate)
                    self.last_stage_timings_ms["selection"] = round((time.perf_counter() - stage_started) * 1000, 2)
                    self.frames_evaluated += 1
                    self._last_evaluated_at = candidate.received_at
                    if selected is None and not self._persist_items and not self._saving:
                        self._publish_progress()
                    if (candidate.width, candidate.height) != self.last_frame_size:
                        logger.info("Camera frames now %dx%d for session %s",
                                    candidate.width, candidate.height, candidate.session_id)
                        self.last_frame_size = (candidate.width, candidate.height)
                    if selected is None:
                        continue
                    self.frames_selected += 1
                    self._persist_items.append({
                        "selected": selected,
                        "received_at": candidate.received_at,
                        "width": candidate.width,
                        "height": candidate.height,
                        # Low-resolution frames (connection ramp-up) are kept
                        # but analysed after full-resolution ones.
                        "score": float(selected.sharpness_score or 0)
                        * float(selected.information_score or 0)
                        * min(1.0, candidate.width * candidate.height / (720 * 1280)),
                    })
                    if len(self._persist_items) > self.MAX_PERSIST_BACKLOG:
                        victim = min(list(self._persist_items)[:-1], key=lambda i: i["score"])
                        self._persist_items.remove(victim)
                        self.persist_dropped += 1
                    self._persist_ready.set()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.processing_failures += 1
                    self.last_processing_error_category = type(exc).__name__
                    self.processing_state = "degraded"
                    logger.exception("Vision frame capture failed for session %s",
                                     candidate.session_id)
                finally:
                    self.buffer.task_done()
        finally:
            self._capture_done = True
            self._persist_ready.set()

    # ------------------------------------------------------------------ save
    def _redact_and_save(self, item):
        """Privacy first: faces are pixelated before anything touches disk.

        The OpenCV cascade is conservative (it can also fire on cups or
        posters); once the analysis has run, the stored copy is re-redacted
        using the detector's person boxes (``_refine_redaction``).
        """
        selected = item["selected"]
        original = selected.image
        started = time.perf_counter()
        try:
            redaction = self._ensure_face_redactor().redact(original)
        except Exception:
            self.face_redaction_failures += 1
            raise
        self.faces_redacted += redaction.faces_redacted
        item["faces_at_capture"] = redaction.faces_redacted
        self.last_stage_timings_ms["redaction"] = round((time.perf_counter() - started) * 1000, 2)
        started = time.perf_counter()
        repository = self._ensure_repository()
        record = repository.save_selected(replace(selected, image=redaction.image), item["received_at"])
        if record.frame_id != selected.frame_id or record.session_id != selected.session_id:
            raise RuntimeError("Persisted frame scope does not match the candidate")
        self.frames_persisted += 1
        self.last_stage_timings_ms["persistence"] = round((time.perf_counter() - started) * 1000, 2)
        return self._encode(original)

    async def _persist_frames(self):
        while True:
            if not self._persist_items:
                if self._capture_done or self._analysis_closed:
                    break
                self._persist_ready.clear()
                await self._persist_ready.wait()
                continue
            if self._analysis_closed:
                break
            item = self._persist_items.popleft()
            self._saving = True
            try:
                jpeg = await asyncio.to_thread(self._redact_and_save, item)
                selected = item["selected"]
                self._enqueue_analysis({
                    "frame_id": selected.frame_id,
                    "session_id": selected.session_id,
                    "captured_at": selected.captured_at,
                    "width": item["width"],
                    "height": item["height"],
                    "score": item["score"],
                    "faces_at_capture": item.get("faces_at_capture", 0),
                    "jpeg": jpeg,
                    "thumb": self._thumbnail(selected.image),
                })
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.processing_failures += 1
                self.last_processing_error_category = type(exc).__name__
                self.processing_state = "degraded"
                logger.exception("Saving frame %s failed", item["selected"].frame_id)
            finally:
                self._saving = False
            if not self._persist_items:
                self._publish_progress(force=True)

    # -------------------------------------------------------- analysis queue
    def _enqueue_analysis(self, item):
        items = self._analysis_items
        items.append(item)
        if len(items) > self.MAX_ANALYSIS_BACKLOG:
            covered = [i for i in items[:-1] if self._bucket(i) in self._analysed_buckets]
            victim = min(covered or items[:-1], key=lambda i: i["score"])
            items.remove(victim)
            self.analysis_dropped += 1
        self._analysis_ready.set()

    # A held-still camera saves a refresh frame every ~2 s. Re-running OCR and
    # detection on an identical view only builds a backlog, so such a frame
    # takes the results of the analysed view it matches (same scene within
    # a few seconds, nearly identical pixels). Frames a waiting question
    # asked for are always analysed for real.
    REUSE_MAX_SECONDS = 6.0
    REUSE_MAX_DIFFERENCE = 3.0          # mean |difference| on a 32x32 grey thumbnail

    @staticmethod
    def _thumbnail(image):
        try:
            import cv2
            import numpy as np

            grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
            return cv2.resize(grey, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
        except Exception:
            return None

    def _reusable_analysis(self, item):
        thumb = item.get("thumb")
        if thumb is None or item.get("priority"):
            return None
        for previous in reversed(self._recent_analyses):
            if previous["session_id"] != item["session_id"]:
                continue
            if abs((previous["captured_at"] - item["captured_at"]).total_seconds()) > self.REUSE_MAX_SECONDS:
                continue
            if previous["thumb"].shape != thumb.shape:
                continue
            if float(abs(previous["thumb"] - thumb).mean()) <= self.REUSE_MAX_DIFFERENCE:
                reply = dict(previous["reply"])
                reply["timings"] = {}
                reply["reused"] = True
                return reply
        return None

    def _remember_analysis(self, item, reply):
        if item.get("thumb") is None:
            return
        kept = {key: reply[key] for key in ("ok", "ocr", "objects") if key in reply}
        self._recent_analyses.append({
            "session_id": item["session_id"], "captured_at": item["captured_at"],
            "thumb": item["thumb"], "reply": kept,
        })

    @staticmethod
    def _bucket(item):
        return (item["session_id"], int(item["captured_at"].timestamp()))

    PRIORITY_WINDOW_SECONDS = 1.5

    def _priority_moment(self):
        """Capture time a waiting question needs analysed first (or None).

        The API writes ``.priority-{session}`` when a question is waiting for
        the frame of its moment; analysing that frame next turns a
        multi-minute visual-model fallback into an instant answer.
        """
        directory = getattr(self.settings, "image_storage_directory", None)
        if directory is None or self.session_id is None:
            return None
        from pathlib import Path

        path = Path(directory) / f".priority-{self.session_id}"
        try:
            stamp = path.stat().st_mtime
        except OSError:
            return None
        cached = getattr(self, "_priority_cache", None)
        if cached is None or cached[0] != stamp:
            try:
                import json

                data = json.loads(path.read_text(encoding="ascii"))
                moment = datetime.fromisoformat(data["moment"])
                expires = datetime.fromisoformat(data["expires"])
            except (OSError, ValueError, KeyError, TypeError):
                return None
            cached = (stamp, moment, expires)
            self._priority_cache = cached
        _, moment, expires = cached
        if datetime.now(timezone.utc) > expires:
            return None
        return moment

    def _take_priority_item(self, items):
        moment = self._priority_moment()
        if moment is None:
            return None
        window = self.PRIORITY_WINDOW_SECONDS
        done = getattr(self, "_priority_done", None)
        if done is None:
            done = self._priority_done = deque(maxlen=2000)
        if any(abs((at - moment).total_seconds()) <= 1.0 for at in done):
            return None
        near = [
            item for item in items
            if item["session_id"] == self.session_id
            and abs((item["captured_at"] - moment).total_seconds()) <= window
        ]
        if not near:
            return None
        sharpest = max(item["score"] for item in near)
        good = [item for item in near if item["score"] >= 0.6 * sharpest]
        choice = min(good, key=lambda item: abs((item["captured_at"] - moment).total_seconds()))
        done.append(choice["captured_at"])
        choice["priority"] = True
        return choice

    def _take_analysis_item(self):
        items = self._analysis_items
        if not items:
            return None
        priority = self._take_priority_item(items)
        if priority is not None:
            items.remove(priority)
            return priority
        newest = items[-1]
        latest = self._latest_analysed_capture
        if latest is None or (newest["captured_at"] - latest).total_seconds() > self.CURRENT_VIEW_STALE_SECONDS:
            choice = newest                      # keep "what is in front of me" fresh
        else:
            buckets = {}
            for item in items:                   # oldest first: cover the route
                key = self._bucket(item)
                if key in self._analysed_buckets:
                    continue
                best = buckets.get(key)
                if best is None or item["score"] > best["score"]:
                    buckets[key] = item
            choice = buckets[min(buckets, key=lambda k: k[1])] if buckets else items[0]
        items.remove(choice)
        return choice

    async def _next_analysis_item(self):
        while True:
            if self._analysis_closed:
                return None
            item = self._take_analysis_item()
            if item is not None:
                return item
            self._analysis_ready.clear()
            await self._analysis_ready.wait()

    # -------------------------------------------------------------- analysis
    def _run_models_in_process(self, jpeg):
        """Injected services (tests / custom deployments) run in-process."""
        reply = {"ok": True, "timings": {}}
        image = self._analysis_image(self._decode(jpeg))
        ocr = self._ensure_ocr()
        if ocr is not None:
            started = time.perf_counter()
            try:
                reply["ocr"] = list(ocr.recognize(image))
            except Exception as exc:
                logger.exception("OCR failed")
                reply["ocr_error"] = f"{type(exc).__name__}: {exc}"
            reply["timings"]["ocr"] = round((time.perf_counter() - started) * 1000, 1)
        detector = self._ensure_detector()
        if detector is not None:
            started = time.perf_counter()
            try:
                reply["objects"] = list(detector.detect(image))
            except Exception as exc:
                logger.exception("Object detection failed")
                reply["detection_error"] = f"{type(exc).__name__}: {exc}"
            reply["timings"]["detection"] = round((time.perf_counter() - started) * 1000, 1)
        return reply

    def _store_analysis(self, item, reply):
        repository = self._ensure_repository()
        failures = []
        ocr_items = tuple(reply.get("ocr") or ())
        detection_items = tuple(reply.get("objects") or ())
        if "ocr_error" in reply:
            self.ocr_processing_failures += 1
            failures.append(("ocr", reply["ocr_error"]))
        elif "ocr" in reply and not repository.add_ocr(item["session_id"], item["frame_id"], ocr_items):
            failures.append(("ocr", "OCR frame persistence scope mismatch"))
        if "detection_error" in reply:
            self.detection_processing_failures += 1
            failures.append(("detection", reply["detection_error"]))
        elif "objects" in reply and not repository.add_objects(item["session_id"], item["frame_id"], detection_items):
            failures.append(("detection", "Object persistence scope mismatch"))
        if "objects" in reply and not reply.get("reused"):
            # A reused analysis keeps the conservative capture-time redaction.
            self._refine_redaction(item, detection_items)
        set_status = getattr(repository, "set_status", None)
        if set_status is not None:
            set_status(item["session_id"], item["frame_id"], "failed" if failures else "completed")
        return repository, failures, ocr_items, detection_items

    def _refine_redaction(self, item, detection_items):
        """Re-redact the stored copy using real person boxes.

        Cascade matches outside every detected person (cups, carpets...)
        are restored; faces inside a detected person stay pixelated.
        """
        persons = [d.bounding_box for d in detection_items if d.label.casefold() == "person"]
        if not item.get("faces_at_capture"):
            return
        store = getattr(self._ensure_repository(), "image_store", None)
        if store is None or not hasattr(store, "replace"):
            return
        try:
            redaction = self._ensure_face_redactor().redact(
                self._decode(item["jpeg"]), person_boxes=persons,
            )
            store.replace(item["frame_id"], redaction.image)
            self.faces_redacted += redaction.faces_redacted - item["faces_at_capture"]
        except Exception:
            logger.exception("Could not refine redaction for frame %s", item["frame_id"])

    async def _index_embedding(self, repository, item, ocr_items, detection_items):
        try:
            embeddings = await asyncio.to_thread(self._ensure_embeddings)
            if embeddings is None:
                return
            result = await asyncio.to_thread(
                embeddings.index_observation, repository, item["session_id"],
                item["frame_id"], ocr_items, detection_items,
            )
            if result is not None:
                self.embeddings_generated += 1
                self.last_embedding_latency_ms = result.latency_ms
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.embedding_processing_failures += 1
            self.last_processing_error_category = type(exc).__name__
            self.processing_state = "degraded"
            logger.exception("Semantic embedding failed for frame %s", item["frame_id"])

    async def _analyse_frames(self):
        self.processing_state = "running"
        try:
            while True:
                item = await self._next_analysis_item()
                if item is None:
                    break
                try:
                    repository = self._ensure_repository()
                    set_status = getattr(repository, "set_status", None)
                    if set_status is not None and not await asyncio.to_thread(
                        set_status, item["session_id"], item["frame_id"], "processing"
                    ):
                        raise RuntimeError("Processing status persistence scope mismatch")
                    reused = self._reusable_analysis(item)
                    if reused is not None:
                        reply = reused
                    elif self._use_analyzer():
                        reply = await asyncio.to_thread(self._analyzer.analyse, item["jpeg"])
                    else:
                        reply = await asyncio.to_thread(self._run_models_in_process, item["jpeg"])
                    if not reply.get("ok"):
                        raise RuntimeError(reply.get("error", "analysis failed"))
                    if reply.get("enhancement") is not None:
                        self.last_enhancement = reply["enhancement"]
                    self.last_stage_timings_ms.update(reply.get("timings") or {})
                    repository, failures, ocr_items, detection_items = await asyncio.to_thread(
                        self._store_analysis, item, reply,
                    )
                    self.frames_analysed += 1
                    if reused is not None:
                        self.analyses_reused += 1
                    elif not failures:
                        self._remember_analysis(item, reply)
                    self._analysed_buckets.add(self._bucket(item))
                    if len(self._analysed_buckets) > 20000:
                        self._analysed_buckets.clear()
                    if self._latest_analysed_capture is None or item["captured_at"] > self._latest_analysed_capture:
                        self._latest_analysed_capture = item["captured_at"]
                    self.last_processed_at = datetime.now(timezone.utc)
                    logger.info(
                        "Frame %s %s: %dx%d captured %s, %d OCR regions [%s], objects [%s], "
                        "timings %s, analysis backlog %d, save backlog %d",
                        item["frame_id"], "failed" if failures else "completed",
                        item["width"], item["height"], item["captured_at"].strftime("%H:%M:%S.%f")[:-3],
                        len(ocr_items), "; ".join(r.text for r in ocr_items)[:120],
                        ", ".join(sorted({d.label for d in detection_items})) or "-",
                        self.last_stage_timings_ms, len(self._analysis_items), len(self._persist_items),
                    )
                    if failures:
                        self.processing_failures += 1
                        self.last_processing_error_category = str(failures[0][1])[:80]
                        self.processing_state = "degraded"
                    else:
                        self.last_processing_error_category = None
                        self.processing_state = "running"
                    if reused is None and not failures and (ocr_items or detection_items) and (
                        self.embedding_service is not None
                        or getattr(self.settings, "embedding_enabled", False)
                    ):
                        # Semantic indexing only while analysis keeps up, so it
                        # never delays OCR/objects for the current view.
                        if len(self._analysis_items) <= 2:
                            await self._index_embedding(repository, item, ocr_items, detection_items)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if self._analysis_unavailable(exc) and await self._requeue_for_retry(item, exc):
                        continue
                    self.processing_failures += 1
                    self.last_processing_error_category = type(exc).__name__
                    self.processing_state = "degraded"
                    logger.error("Vision frame analysis failed for frame %s: %s", item["frame_id"], exc)
                    try:
                        await asyncio.to_thread(
                            self._ensure_repository().set_status,
                            item["session_id"], item["frame_id"], "failed",
                        )
                    except Exception:
                        pass
        finally:
            self.processing_state = "stopped"

    # A frame is retried while the analysis process is loading, restarting or
    # backing off: that is not the frame's fault. Only a frame that keeps
    # failing on a working analyser (e.g. it times out every time) is failed.
    MAX_FRAME_TIMEOUTS = 2
    ANALYSIS_RETRY_DELAY = 2.0

    @staticmethod
    def _analysis_unavailable(exc):
        from vision.analysis.analyzer_process import AnalyzerUnavailable

        return isinstance(exc, AnalyzerUnavailable)

    async def _requeue_for_retry(self, item, exc):
        from vision.analysis.analyzer_process import AnalyzerTimeout

        if isinstance(exc, AnalyzerTimeout) and "analyse timed out" in str(exc).lower():
            item["timeouts"] = item.get("timeouts", 0) + 1
            if item["timeouts"] >= self.MAX_FRAME_TIMEOUTS:
                return False                  # this frame itself is the problem
        self.analysis_retries = getattr(self, "analysis_retries", 0) + 1
        self.last_processing_error_category = type(exc).__name__
        self.processing_state = "degraded"
        try:
            await asyncio.to_thread(
                self._ensure_repository().set_status,
                item["session_id"], item["frame_id"], "pending",
            )
        except Exception:
            pass
        # Back into the queue in capture order; the normal priority rules
        # (question moment, current view, route coverage) pick it again.
        items = self._analysis_items
        position = len(items)
        while position > 0 and items[position - 1]["captured_at"] > item["captured_at"]:
            position -= 1
        items.insert(position, item)
        self._analysis_ready.set()
        if self.analysis_retries == 1 or self.analysis_retries % 50 == 0:
            logger.warning(
                "Analysis process unavailable (%s); %d frame(s) kept for retry.",
                exc, self.analysis_retries,
            )
        # Wait for the analyser instead of spinning through the backlog.
        await asyncio.sleep(self.ANALYSIS_RETRY_DELAY)
        return True

    async def _monitor_event_loop(self):
        """Log (with every thread's stack) if the event loop stalls."""
        import faulthandler
        import sys

        loop = asyncio.get_running_loop()
        while True:
            expected = loop.time() + 1.0
            await asyncio.sleep(1.0)
            lag = loop.time() - expected
            if lag > 3.0:
                logger.warning("Vision worker event loop stalled for %.1f s", lag)
                try:
                    faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
                except Exception:
                    pass

    def _start_processing(self):
        if self._processing_task is not None:
            raise RuntimeError("Frame processing is already running")
        self._start_analyzer()
        self._analysis_closed = False
        self._capture_done = False
        self._capture_task = asyncio.create_task(self._capture_frames())
        self._persist_task = asyncio.create_task(self._persist_frames())
        self._processing_task = asyncio.create_task(self._analyse_frames())
        self._monitor_task = asyncio.create_task(self._monitor_event_loop())

    def _start_preload(self):
        """Kept for callers: models now load in the analysis process."""
        self._start_analyzer()

    async def _stop_processing(self):
        tasks = [t for t in (self._capture_task, self._persist_task, self._processing_task)
                 if t is not None]
        if self._monitor_task is not None:
            self._monitor_task.cancel()
            self._monitor_task = None
        if self._analyzer is not None:
            analyzer, self._analyzer = self._analyzer, None
            threading.Thread(target=analyzer.close, daemon=True).start()
        if self._analyzer_task is not None:
            self._analyzer_task = None
        if not tasks:
            self.processing_state = "stopped"
            return
        # Saved-but-unanalysed frames remain pending evidence; the retention
        # job deletes them with the stopped session's other frames.
        self._analysis_closed = True
        self._analysis_ready.set()
        self._persist_ready.set()
        try:
            await asyncio.wait_for(asyncio.shield(asyncio.gather(*tasks)), timeout=4)
        except asyncio.TimeoutError:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise RuntimeError("Frame processing did not stop cleanly") from None
        finally:
            if all(task.done() for task in tasks):
                self._capture_task = None
                self._persist_task = None
                self._processing_task = None
                self._analysis_items.clear()
                self._persist_items.clear()

    async def start(self):
        if self.state != WorkerState.CREATED:
            raise RuntimeError("Worker can only start once")
        self.state = WorkerState.STARTING
        logger.info("Starting vision worker")
        self.state = WorkerState.RUNNING
        logger.info("Vision worker lifecycle initialized")

    async def start_session(self, session_id: UUID, token: str | None = None,
                            room_name: str | None = None, token_provider=None):
        if not isinstance(session_id, UUID):
            raise TypeError("session_id must be a UUID")
        if token_provider is None:
            if not isinstance(token, str) or not token.strip():
                raise ValueError("Authorized LiveKit credentials are required")
        elif not callable(token_provider):
            raise TypeError("token_provider must be callable")
        expected_room = f"visionassist_{session_id}"
        if room_name is not None and room_name != expected_room:
            raise ValueError("Room name does not match session ID")
        # Load OCR/detection models in a worker thread while LiveKit connects.
        # Loading them lazily on the event loop used to freeze frame reception
        # for tens of seconds at the start of every session.
        self._start_preload()
        async with self._session_lock:
            if self.state != WorkerState.RUNNING:
                raise RuntimeError("Worker must be running before starting a session")
            if self.subscriber is not None:
                raise RuntimeError("This worker already owns a session")
            if self.buffer.is_closed:
                raise RuntimeError("Worker frame buffer is closed")
            subscriber = LiveKitSubscriber(
                session_id=session_id, buffer=self.buffer,
                server_url=self.settings.livekit_url,
                participant_identity=f"vision_{session_id}",
                room_name=expected_room, frame_rate_limit=self.settings.sampling_fps,
            )
            self.subscriber = subscriber
            self.session_id = session_id
            self._start_task = asyncio.current_task()
            try:
                if token_provider is not None:
                    await subscriber.connect_with_retry(token_provider, max_attempts=3,
                                                        initial_delay=1.0, max_delay=8.0)
                else:
                    await subscriber.connect(token)
                if self.state != WorkerState.RUNNING:
                    raise asyncio.CancelledError()
                self._start_processing()
            except BaseException:
                await subscriber.disconnect()
                self.subscriber = None
                self.session_id = None
                raise
            finally:
                self._start_task = None
            logger.info("Vision session started: %s", session_id)

    def get_health(self):
        processing = {
            "processing_state": self.processing_state,
            "frames_evaluated": self.frames_evaluated,
            "frames_selected": self.frames_selected,
            "frames_persisted": self.frames_persisted,
            "frames_analysed": self.frames_analysed,
            "analysis_backlog": len(self._analysis_items),
            "analysis_dropped": self.analysis_dropped,
            "analysis_retries": self.analysis_retries,
            "analyses_reused": self.analyses_reused,
            "save_backlog": len(self._persist_items),
            "analysis_process": (
                dict(self._analyzer.status, restarts=self._analyzer.restarts)
                if self._analyzer is not None else None
            ),
            "save_dropped": self.persist_dropped,
            "last_frame_size": list(self.last_frame_size),
            "faces_redacted": self.faces_redacted,
            "face_redaction_failures": self.face_redaction_failures,
            "processing_failures": self.processing_failures,
            "ocr_processing_failures": self.ocr_processing_failures,
            "detection_processing_failures": self.detection_processing_failures,
            "embedding_processing_failures": self.embedding_processing_failures,
            "embeddings_generated": self.embeddings_generated,
            "last_embedding_latency_ms": self.last_embedding_latency_ms,
            "last_stage_timings_ms": dict(self.last_stage_timings_ms),
            "last_enhancement": self.last_enhancement,
            "last_processed_at": (
                self.last_processed_at.isoformat()
                if self.last_processed_at is not None else None
            ),
            "last_processing_error_category": (
                self.last_processing_error_category
            ),
        }
        if self.subscriber is not None:
            return {
                "worker_state": self.state.value,
                **self.subscriber.get_health(),
                **processing,
            }
        return {
            "worker_state": self.state.value,
            "connection_state": "stopped" if self.state == WorkerState.STOPPED else "disconnected",
            "session_id": None, "room_name": None, "publisher_identity": None,
            "track_sid": None, "frames_received": 0,
            "frames_dropped": self.buffer.dropped_frames,
            "queue_depth": self.buffer.size, "last_received_at": None,
            "last_error_category": None, "started_at": None,
            **processing,
        }

    async def stop_session(self, session_id: UUID | None = None):
        if session_id is not None and self.session_id is not None and session_id != self.session_id:
            raise ValueError("Cannot stop a different session")
        start_task = self._start_task
        if start_task is not None and start_task is not asyncio.current_task():
            start_task.cancel()
        async with self._session_lock:
            if self.subscriber is None:
                return
            if session_id is not None and session_id != self.session_id:
                raise ValueError("Cannot stop a different session")
            subscriber = self.subscriber
            processing_error = None
            try:
                await subscriber.disconnect()
            finally:
                self.buffer.clear()
                self.buffer.close()
                try:
                    await self._stop_processing()
                except Exception as exc:
                    processing_error = exc
                self.subscriber = None
                self.session_id = None
                self._shutdown_event.set()
                if hasattr(self.selector, "reset"):
                    self.selector.reset(session_id)
            logger.info("Vision session stopped")
            if processing_error is not None:
                raise processing_error

    async def stop(self):
        start_task = self._start_task
        if start_task is not None and start_task is not asyncio.current_task():
            start_task.cancel()
        async with self._session_lock:
            if self.state == WorkerState.STOPPED:
                return
            self.state = WorkerState.STOPPING
            processing_error = None
            try:
                if self.subscriber is not None:
                    await self.subscriber.disconnect()
            finally:
                self.buffer.clear()
                self.buffer.close()
                try:
                    await self._stop_processing()
                except Exception as exc:
                    processing_error = exc
                self.subscriber = None
                self.session_id = None
                self._shutdown_event.set()
                self.state = WorkerState.STOPPED
            logger.info("Vision worker stopped")
            if processing_error is not None:
                raise processing_error

    async def run(self):
        await self.start()
        try:
            await self._shutdown_event.wait()
        finally:
            await self.stop()


async def main():
    settings = VisionSettings.from_env()
    configure_logging(settings.log_level)
    worker = VisionWorker(settings)
    try:
        await worker.run()
    except asyncio.CancelledError:
        await worker.stop()
        raise


if __name__ == "__main__":
    asyncio.run(main())
