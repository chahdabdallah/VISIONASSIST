"""Trusted, session-scoped ingestion worker (no public API or token creation)."""
import asyncio
import logging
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
                 ocr_service=None, detector=None, embedding_service=None):
        self.settings = settings
        self.buffer = FrameBuffer(settings.max_queue_size)
        self.selector = selector
        self.repository = repository
        self.ocr_service = ocr_service
        self.detector = detector
        self.embedding_service = embedding_service
        self.state = WorkerState.CREATED
        self._shutdown_event = asyncio.Event()
        self._session_lock = asyncio.Lock()
        self.subscriber = None
        self.session_id = None
        self._start_task = None
        self._processing_task = None
        self.processing_state = "idle"
        self.frames_evaluated = 0
        self.frames_selected = 0
        self.frames_persisted = 0
        self.processing_failures = 0
        self.ocr_processing_failures = 0
        self.detection_processing_failures = 0
        self.embedding_processing_failures = 0
        self.embeddings_generated = 0
        self.last_embedding_latency_ms = None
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
                    self.settings, "selection_max_evaluation_fps", 2.0
                ),
                max_retained_fps=getattr(
                    self.settings, "selection_max_retained_fps", 1.0
                ),
                refresh_seconds=getattr(
                    self.settings, "selection_refresh_seconds", 8.0
                ),
                history_size=getattr(
                    self.settings, "selection_history_size", 20
                ),
            )
        return self.selector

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
            return self.image_enhancer.enhance(image)
        except Exception as exc:
            # Enhancement is an optional aid. A failure must never discard a
            # valid frame or prevent the primary OCR/detector from running.
            logger.warning(
                "Conditional image enhancement skipped: %s", type(exc).__name__,
            )
            return image

    def _ensure_embeddings(self):
        if self.embedding_service is None and getattr(self.settings, "embedding_enabled", False):
            from vision.embeddings.embedding_service import (
                EmbeddingModelSpec,
                SentenceTransformerEmbeddingService,
            )
            model_path = getattr(self.settings, "embedding_model_path", None)
            self.embedding_service = SentenceTransformerEmbeddingService(
                EmbeddingModelSpec(
                    identifier=str(model_path or self.settings.embedding_model),
                    revision=self.settings.embedding_model_revision,
                    device=getattr(self.settings, "embedding_device", "cpu"),
                    local_files_only=getattr(self.settings, "embedding_local_files_only", True),
                )
            )
        return self.embedding_service

    async def _process_frames(self):
        self.processing_state = "running"
        try:
            while True:
                try:
                    candidate = await self.buffer.get()
                except RuntimeError:
                    if self.buffer.is_closed:
                        break
                    raise

                try:
                    selected = await asyncio.to_thread(
                        self._ensure_selector().select, candidate
                    )
                    self.frames_evaluated += 1
                    if selected is None:
                        continue

                    self.frames_selected += 1
                    record = await asyncio.to_thread(
                        self._ensure_repository().save_selected,
                        selected,
                        candidate.received_at,
                    )
                    if (
                        record.frame_id != selected.frame_id
                        or record.session_id != candidate.session_id
                    ):
                        raise RuntimeError(
                            "Persisted frame scope does not match the candidate"
                        )
                    self.frames_persisted += 1
                    repository = self._ensure_repository()
                    set_status = getattr(repository, "set_status", None)
                    if set_status is not None and not await asyncio.to_thread(
                        set_status, selected.session_id, selected.frame_id, "processing"
                    ):
                        raise RuntimeError("Processing status persistence scope mismatch")

                    failures = []
                    embedding_failed = False
                    ocr_items = ()
                    detection_items = ()
                    analysis_image = self._analysis_image(selected.image)
                    ocr = self._ensure_ocr()
                    if ocr is not None:
                        try:
                            ocr_items = await asyncio.to_thread(ocr.recognize, analysis_image)
                            if not await asyncio.to_thread(
                                repository.add_ocr,
                                selected.session_id, selected.frame_id, ocr_items,
                            ):
                                raise RuntimeError("OCR frame persistence scope mismatch")
                        except Exception as exc:
                            self.ocr_processing_failures += 1
                            failures.append(("ocr", exc))
                            logger.exception("OCR failed for frame %s", selected.frame_id)

                    detector = self._ensure_detector()
                    if detector is not None:
                        try:
                            detection_items = await asyncio.to_thread(
                                detector.detect, analysis_image
                            )
                            if not await asyncio.to_thread(
                                repository.add_objects,
                                selected.session_id, selected.frame_id, detection_items,
                            ):
                                raise RuntimeError("Object persistence scope mismatch")
                        except Exception as exc:
                            self.detection_processing_failures += 1
                            failures.append(("detection", exc))
                            logger.exception(
                                "Object detection failed for frame %s", selected.frame_id
                            )

                    # Semantic indexing is deliberately independent of frame
                    # ingestion: an unavailable model leaves the real OCR and
                    # detection evidence intact instead of blocking video.
                    embeddings = self._ensure_embeddings()
                    if embeddings is not None:
                        try:
                            result = await asyncio.to_thread(
                                embeddings.index_observation,
                                repository, selected.session_id, selected.frame_id,
                                ocr_items, detection_items,
                            )
                            if result is not None:
                                self.embeddings_generated += 1
                                self.last_embedding_latency_ms = result.latency_ms
                        except Exception as exc:
                            embedding_failed = True
                            self.embedding_processing_failures += 1
                            self.last_processing_error_category = type(exc).__name__
                            self.processing_state = "degraded"
                            logger.exception(
                                "Semantic embedding failed for frame %s", selected.frame_id
                            )

                    if set_status is not None:
                        await asyncio.to_thread(
                            set_status, selected.session_id, selected.frame_id,
                            "failed" if failures else "completed",
                        )
                    self.last_processed_at = datetime.now(timezone.utc)
                    if failures or embedding_failed:
                        self.processing_failures += 1
                        if failures:
                            self.last_processing_error_category = type(failures[0][1]).__name__
                        self.processing_state = "degraded"
                    else:
                        self.last_processing_error_category = None
                        self.processing_state = "running"
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.processing_failures += 1
                    self.last_processing_error_category = type(exc).__name__
                    self.processing_state = "degraded"
                    logger.exception(
                        "Vision frame processing failed for session %s",
                        candidate.session_id,
                    )
                finally:
                    self.buffer.task_done()
        finally:
            self.processing_state = "stopped"

    def _start_processing(self):
        if self._processing_task is not None:
            raise RuntimeError("Frame processing is already running")
        self._ensure_selector()
        self._processing_task = asyncio.create_task(self._process_frames())

    async def _stop_processing(self):
        task = self._processing_task
        if task is None:
            self.processing_state = "stopped"
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=4)
        except asyncio.TimeoutError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise RuntimeError("Frame processing did not stop cleanly") from None
        finally:
            if task.done():
                self._processing_task = None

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
            "processing_failures": self.processing_failures,
            "ocr_processing_failures": self.ocr_processing_failures,
            "detection_processing_failures": self.detection_processing_failures,
            "embedding_processing_failures": self.embedding_processing_failures,
            "embeddings_generated": self.embeddings_generated,
            "last_embedding_latency_ms": self.last_embedding_latency_ms,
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
