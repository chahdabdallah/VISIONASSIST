"""Isolated analysis process for OCR, object detection and text embeddings.

Why a separate process
----------------------
PaddlePaddle and PyTorch were previously imported and run on background
threads of the vision worker, next to LiveKit's native threads. On Windows
this deadlocked during model import (the worker logged no "Creating model"
line for 23 minutes), so no frame was ever analysed. Here every model is
imported, loaded and run on the *main thread of its own process*, strictly
one job at a time. The vision worker keeps receiving, checking and saving
camera frames no matter what happens in this process.

Watchdog
--------
* The child arms ``faulthandler.dump_traceback_later`` around model loading
  and every job, so a stall writes every thread's stack to the worker log.
* The parent (:class:`AnalyzerClient`) gives every job a deadline. A job
  that misses it kills the child; the next job starts a fresh one.

Protocol
--------
Length-prefixed pickles behind a magic marker on the child's original stdout.
The child immediately points fd 1 at stderr so library prints can never
corrupt the protocol. Both ends are this repository's trusted code.
"""
from __future__ import annotations

import faulthandler
import itertools
import logging
import os
import pickle
import queue
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

MAGIC = b"VAA1"
MAX_MESSAGE = 64 * 1024 * 1024
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


class AnalyzerUnavailable(RuntimeError):
    """The analysis process is not running or could not load its models."""


class AnalyzerTimeout(AnalyzerUnavailable):
    """A job missed its deadline; the analysis process was restarted."""


# --------------------------------------------------------------------- framing
def write_message(stream, message) -> None:
    data = pickle.dumps(message, protocol=pickle.HIGHEST_PROTOCOL)
    if len(data) > MAX_MESSAGE:
        raise ValueError("Analysis message is too large")
    stream.write(MAGIC + struct.pack(">I", len(data)) + data)
    stream.flush()


def _read_exact(stream, size):
    chunks, remaining = [], size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            raise EOFError("Analysis stream closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_message(stream):
    window = _read_exact(stream, 4)
    while window != MAGIC:               # resynchronise after stray bytes
        window = window[1:] + _read_exact(stream, 1)
    (size,) = struct.unpack(">I", _read_exact(stream, 4))
    if size > MAX_MESSAGE:
        raise ValueError("Analysis message is too large")
    return pickle.loads(_read_exact(stream, size))


def analysis_threads() -> int:
    configured = os.environ.get("VISION_ANALYSIS_THREADS")
    if configured:
        return max(1, min(16, int(configured)))
    # Leave most cores to the camera worker, Whisper and the answer model.
    return max(2, min(4, (os.cpu_count() or 4) // 3))


# --------------------------------------------------------------- child process
class AnalysisServices:
    """Models owned by the analysis process (main thread only)."""

    def __init__(self, settings):
        self.settings = settings
        self.ocr = None
        self.detector = None
        self.enhancer = None
        self.encoder = None
        self.status = {}

    def load(self):
        started = time.perf_counter()
        settings = self.settings
        threads = analysis_threads()
        try:
            import cv2

            cv2.setNumThreads(threads)
        except Exception:
            pass
        if getattr(settings, "enhancement_enabled", False):
            from vision.enhancement.image_enhancer import OpenCVImageEnhancer

            self.enhancer = OpenCVImageEnhancer()

        if getattr(settings, "ocr_enabled", False):
            self._load_step("ocr", self._load_ocr, threads)
        if getattr(settings, "detection_enabled", False):
            self._load_step("detector", self._load_detector, threads)
        self.status["load_seconds"] = round(time.perf_counter() - started, 1)
        return dict(self.status)

    def _load_step(self, name, loader, threads):
        started = time.perf_counter()
        try:
            loader(threads)
        except Exception as exc:
            logger.exception("Analysis %s could not be loaded", name)
            self.status[name] = f"failed: {type(exc).__name__}: {exc}"[:300]
            if name == "ocr":
                self.ocr = None
            else:
                self.detector = None
        else:
            self.status[name] = f"ready in {time.perf_counter() - started:.1f} s"
            logger.info("Analysis %s %s", name, self.status[name])

    def _load_ocr(self, threads):
        import numpy as np

        from vision.ocr.ocr_service import PaddleOCRService

        self.ocr = PaddleOCRService(
            languages=getattr(self.settings, "ocr_languages", ("en", "fr")),
            min_confidence=getattr(self.settings, "ocr_min_confidence", 0.0),
            model_directory=getattr(self.settings, "ocr_model_directory", None),
            cpu_threads=threads,
        )
        # A real inference loads the weights now instead of on the first
        # camera frame.
        self.ocr.recognize(np.full((96, 160, 3), 200, dtype=np.uint8))

    def _load_detector(self, threads):
        import numpy as np

        try:
            import torch

            torch.set_num_threads(threads)
        except Exception:
            pass
        from vision.detection.object_detector import YOLOXObjectDetector

        settings = self.settings
        confidence = getattr(settings, "detection_confidence", 0.4)
        backend = getattr(settings, "detection_backend", "yolox")
        blank = np.full((160, 160, 3), 127, dtype=np.uint8)
        if backend == "accurate":
            try:
                self.detector = self._accurate_detector(settings, blank)
                self.status["detector_model"] = "yolo11s+yoloe"
                return
            except Exception as exc:
                # YOLOX still works; say why the better models are missing.
                self.status["detector_model"] = f"yolox (accurate unavailable: {exc})"[:300]
                logger.warning("Accurate detector unavailable, using YOLOX: %s", exc)
        fixed = YOLOXObjectDetector(checkpoint=settings.yolox_checkpoint, confidence=confidence)
        fixed.detect(blank)
        if backend in ("yolox", "accurate"):
            self.detector = fixed
            return
        from vision.detection.open_vocabulary_detector import (
            DEFAULT_ACCESSIBILITY_CLASSES, YOLOWorldDetector,
        )

        open_detector = YOLOWorldDetector(
            checkpoint=settings.yolo_world_checkpoint,
            classes=getattr(settings, "open_vocabulary_classes", ()) or DEFAULT_ACCESSIBILITY_CLASSES,
            confidence=confidence,
        )
        try:
            open_detector.detect(blank)
        except Exception as exc:
            # YOLOX alone still covers people, cups, bottles, chairs, cars...
            self.status["open_vocabulary"] = f"unavailable: {exc}"[:300]
            logger.warning("YOLO-World unavailable, using YOLOX only: %s", exc)
            self.detector = fixed
            return
        self.status["open_vocabulary"] = "ready"
        if backend == "open_vocabulary":
            self.detector = open_detector
        else:
            from vision.detection.hybrid_detector import HybridAccessibilityDetector

            self.detector = HybridAccessibilityDetector(fixed, open_detector)

    @staticmethod
    def _accurate_detector(settings, blank):
        import numpy as np

        from vision.detection.ultralytics_detector import ConsensusDetector, UltralyticsDetector

        primary = UltralyticsDetector(
            checkpoint=getattr(settings, "yolo11_checkpoint", ""), name="YOLO11s COCO",
            confidence=0.25, image_size=512,
        )
        secondary = UltralyticsDetector(
            checkpoint=getattr(settings, "yoloe_checkpoint", ""), name="YOLOE-11s open vocabulary",
            confidence=0.25, image_size=512,
        )
        detector = ConsensusDetector(primary, secondary)
        # Load both models and run them once (first inference is slow).
        warm = np.full((480, 640, 3), 127, dtype=np.uint8)
        detector.detect(warm)
        detector.detect(blank)
        return detector

    def _load_encoder(self):
        if self.encoder is None:
            from sentence_transformers import SentenceTransformer

            settings = self.settings
            identifier = str(getattr(settings, "embedding_model_path", None) or settings.embedding_model)
            kwargs = {
                "device": getattr(settings, "embedding_device", "cpu"),
                "revision": getattr(settings, "embedding_model_revision", None) or None,
                "local_files_only": getattr(settings, "embedding_local_files_only", True),
            }
            self.encoder = SentenceTransformer(identifier, **kwargs)
        return self.encoder

    def analyse(self, jpeg):
        import cv2
        import numpy as np

        image = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Unreadable frame")
        timings, response = {}, {"ok": True}
        if self.enhancer is not None:
            try:
                result = self.enhancer.enhance_with_metadata(image)
                image = result.image
                response["enhancement"] = {
                    "applied": result.applied, "method": result.method,
                    "mean_luminance": round(result.mean_luminance, 2),
                    "luminance_contrast": round(result.luminance_contrast, 2),
                }
            except Exception as exc:
                response["enhancement"] = {"applied": False, "error_category": type(exc).__name__}
        if self.ocr is not None:
            started = time.perf_counter()
            try:
                response["ocr"] = list(self.ocr.recognize(image))
            except Exception as exc:
                response["ocr_error"] = f"{type(exc).__name__}: {exc}"[:300]
            timings["ocr"] = round((time.perf_counter() - started) * 1000, 1)
        if self.detector is not None:
            started = time.perf_counter()
            try:
                response["objects"] = list(self.detector.detect(image))
            except Exception as exc:
                response["detection_error"] = f"{type(exc).__name__}: {exc}"[:300]
            timings["detection"] = round((time.perf_counter() - started) * 1000, 1)
        response["timings"] = timings
        return response

    def encode(self, texts):
        vectors = self._load_encoder().encode(
            list(texts), normalize_embeddings=True, show_progress_bar=False,
        )
        return {"ok": True, "vectors": [list(map(float, row)) for row in vectors]}

    def handle(self, request):
        operation = request.get("op")
        if operation == "analyse":
            return self.analyse(request["jpeg"])
        if operation == "encode":
            return self.encode(request["texts"])
        if operation == "ping":
            return {"ok": True}
        raise ValueError(f"Unknown analysis operation {operation!r}")


def serve(settings, request_stream, reply_stream, *, services=None):
    services = services or AnalysisServices(settings)
    faulthandler.dump_traceback_later(120, repeat=True, file=sys.stderr)
    try:
        status = services.load()
    finally:
        faulthandler.cancel_dump_traceback_later()
    write_message(reply_stream, {"op": "ready", **status,
                                 "ocr_ready": services.ocr is not None,
                                 "detector_ready": services.detector is not None})
    while True:
        try:
            request = read_message(request_stream)
        except EOFError:
            return
        if request.get("op") == "exit":
            return
        faulthandler.dump_traceback_later(float(request.get("watchdog", 60)), file=sys.stderr)
        try:
            reply = services.handle(request)
        except Exception as exc:
            logger.exception("Analysis job failed")
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        finally:
            faulthandler.cancel_dump_traceback_later()
        reply["id"] = request.get("id")
        write_message(reply_stream, reply)


def _exit_with_parent(parent_pid):
    """Never outlive the worker/API process that started this one."""
    def watch():
        while True:
            time.sleep(2)
            alive = True
            try:
                import psutil

                alive = psutil.pid_exists(parent_pid)
            except ImportError:
                alive = os.getppid() == parent_pid
            if not alive:
                os._exit(0)

    threading.Thread(target=watch, name="parent-watch", daemon=True).start()


def main():
    _exit_with_parent(int(os.environ.get("VISION_ANALYZER_PARENT_PID", os.getppid())))
    # Keep the original stdout for the protocol; send everything else that
    # libraries print (Paddle, Ultralytics...) to stderr = the worker log.
    reply_stream = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    faulthandler.enable(file=sys.stderr)
    logging.basicConfig(
        level=logging.INFO, stream=sys.stderr,
        format="%(asctime)s %(levelname)s analyzer %(name)s %(message)s",
    )
    from vision.config.settings import VisionSettings

    settings = VisionSettings.from_env()
    logger.info("Analysis process %d loading models (%d CPU threads)", os.getpid(), analysis_threads())
    serve(settings, sys.stdin.buffer, reply_stream)


# --------------------------------------------------------------- parent client
class AnalyzerClient:
    """Thread-safe handle on the analysis process, restarted on failure."""

    def __init__(self, *, command=None, load_timeout=300.0, job_timeout=60.0, env=None):
        self.command = command or [sys.executable, "-u", "-m", "vision.analysis.analyzer_process"]
        self.load_timeout = load_timeout
        self.job_timeout = job_timeout
        self.extra_env = dict(env or {})
        self._lock = threading.Lock()
        self._process = None
        self._replies = None
        self._ids = itertools.count(1)
        self.status = {"state": "stopped"}
        self.restarts = 0
        self._failures = 0
        self._retry_after = 0.0
        self._closed = False
        import atexit

        atexit.register(self.close)

    # lifecycle ---------------------------------------------------------
    def _spawn(self):
        threads = str(analysis_threads())
        environment = dict(os.environ)
        environment.update({
            "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8",
            "OMP_NUM_THREADS": threads, "MKL_NUM_THREADS": threads,
            "OPENBLAS_NUM_THREADS": threads, "KMP_DUPLICATE_LIB_OK": "TRUE",
            "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
            "YOLO_OFFLINE": "True", "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "VISION_ANALYZER_PARENT_PID": str(os.getpid()),
        })
        environment.update(self.extra_env)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        process = subprocess.Popen(
            self.command, cwd=str(REPOSITORY_ROOT), env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None,
            creationflags=flags,
        )
        if self._closed:                 # closed while we were starting it
            process.kill()
            process.wait(timeout=10)
            raise AnalyzerUnavailable("Analysis is shut down")
        replies = queue.Queue()

        def reader():
            try:
                while True:
                    replies.put(read_message(process.stdout))
            except Exception:
                replies.put(None)

        threading.Thread(target=reader, name="analysis-reader", daemon=True).start()
        self._process, self._replies = process, replies
        self.status = {"state": "loading", "pid": process.pid}
        started = time.monotonic()
        try:
            ready = None
            deadline = time.monotonic() + self.load_timeout
            while ready is None and time.monotonic() < deadline:
                if self._closed:
                    self._kill("shut down while loading")
                    raise AnalyzerUnavailable("Analysis is shut down")
                try:
                    ready = replies.get(timeout=0.5)
                except queue.Empty:
                    continue
                if ready is None:
                    break
            if ready is None and time.monotonic() >= deadline:
                raise queue.Empty
        except queue.Empty:
            self._kill("loading took longer than %.0f s" % self.load_timeout)
            raise AnalyzerTimeout("Analysis models did not load in time") from None
        if not isinstance(ready, dict) or ready.get("op") != "ready":
            self._kill("exited while loading")
            raise AnalyzerUnavailable("Analysis process exited while loading its models")
        ready = {k: v for k, v in ready.items() if k != "op"}
        self.status = {"state": "ready", "pid": process.pid,
                       "started_in_seconds": round(time.monotonic() - started, 1), **ready}
        logger.info("Analysis process ready: %s", self.status)

    def _kill(self, reason):
        process, self._process = self._process, None
        self.status = {"state": "restarting", "reason": reason}
        if process is None:
            return
        logger.error("Stopping analysis process %s: %s", process.pid, reason)
        try:
            process.kill()
            process.wait(timeout=10)
        except Exception:
            pass

    def _ensure_running(self):
        if self._closed:
            raise AnalyzerUnavailable("Analysis is shut down")
        if self._process is not None and self._process.poll() is None:
            return
        if self._process is not None:
            self._kill(f"exited with code {self._process.returncode}")
        now = time.monotonic()
        if now < self._retry_after:
            raise AnalyzerUnavailable("Analysis process is restarting")
        try:
            if self.status.get("state") not in ("stopped", "loading"):
                self.restarts += 1
            self._spawn()
            self._failures = 0
        except AnalyzerUnavailable:
            self._failures += 1
            self._retry_after = time.monotonic() + min(60, 5 * self._failures)
            raise

    def start(self):
        """Start and wait for the models (call from a worker thread)."""
        with self._lock:
            self._ensure_running()
            return dict(self.status)

    def request(self, message, *, timeout=None):
        timeout = self.job_timeout if timeout is None else timeout
        with self._lock:
            self._ensure_running()
            message = dict(message, id=next(self._ids), watchdog=max(5.0, timeout - 2))
            try:
                write_message(self._process.stdin, message)
            except (OSError, ValueError):
                self._kill("request pipe closed")
                raise AnalyzerUnavailable("Analysis process stopped") from None
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._kill(f"{message['op']} job exceeded {timeout:.0f} s")
                    raise AnalyzerTimeout(f"Analysis {message['op']} timed out")
                try:
                    reply = self._replies.get(timeout=remaining)
                except queue.Empty:
                    continue
                if reply is None:
                    self._kill("exited during a job")
                    raise AnalyzerUnavailable("Analysis process stopped during a job")
                if reply.get("id") == message["id"]:
                    return reply

    def analyse(self, jpeg, *, timeout=None):
        return self.request({"op": "analyse", "jpeg": jpeg}, timeout=timeout)

    def encode(self, texts, *, timeout=None):
        reply = self.request({"op": "encode", "texts": list(texts)}, timeout=timeout or 120)
        if not reply.get("ok"):
            raise RuntimeError(reply.get("error", "Embedding failed"))
        return reply["vectors"]

    def close(self):
        # No lock: shutting down must not wait behind a running job.
        self._closed = True
        process, self._process = self._process, None
        self.status = {"state": "stopped"}
        if process is None:
            return
        try:
            write_message(process.stdin, {"op": "exit"})
            process.stdin.close()
            process.wait(timeout=5)
        except Exception:
            try:
                process.kill()
                process.wait(timeout=5)
            except Exception:
                pass


class RemoteEncoder:
    """SentenceTransformer-compatible ``encode`` backed by the analysis process."""

    def __init__(self, client):
        self.client = client

    def encode(self, texts, **_kwargs):
        import numpy as np

        if isinstance(texts, str):
            return np.asarray(self.client.encode([texts])[0], dtype=np.float32)
        return np.asarray(self.client.encode(texts), dtype=np.float32)


if __name__ == "__main__":
    main()


def search_embedding_service():
    """Query-side embedding service backed by an encoder-only child process.

    The API process never imports PyTorch: the multilingual sentence model is
    loaded in its own process (same isolation as the frame analyser).
    """
    from vision.embeddings.embedding_service import (
        EmbeddingModelSpec, SentenceTransformerEmbeddingService,
    )

    database_url = os.environ.get("VISION_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    client = AnalyzerClient(job_timeout=120, env={
        "VISION_OCR_ENABLED": "false", "VISION_DETECTION_ENABLED": "false",
        "VISION_IMAGE_ENHANCEMENT_ENABLED": "false",
        "VISION_DATABASE_URL": database_url,
        "VISION_LIVEKIT_URL": os.environ.get("VISION_LIVEKIT_URL") or "ws://127.0.0.1:7880",
        "VISION_WORKER_IDENTITY": "search-encoder",
        "VISION_EMBEDDING_ENABLED": "true",
    })
    path = os.environ.get("VISION_EMBEDDING_MODEL_PATH")
    spec = EmbeddingModelSpec(
        identifier=path or os.environ.get(
            "VISION_EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
        revision=os.environ.get("VISION_EMBEDDING_MODEL_REVISION", ""),
        device=os.environ.get("VISION_EMBEDDING_DEVICE", "cpu"),
        local_files_only=os.environ.get("VISION_EMBEDDING_LOCAL_FILES_ONLY", "true").lower() != "false",
    )
    service = SentenceTransformerEmbeddingService(spec, model_loader=lambda _spec: RemoteEncoder(client))
    service.analyzer_client = client
    return service


# --------------------------------------------------------------- prewarming
# The OCR + detector models take seconds on a fast PC but minutes on a busy
# laptop. The backend keeps one spare vision worker process ready, and that
# process starts its analyser at launch, so a new session finds the models
# already loaded instead of answering its first questions without them.
_PREWARMED = None
_PREWARM_LOCK = threading.Lock()


def prewarm(job_timeout=60.0):
    """Start loading an analyser in the background (idempotent)."""
    global _PREWARMED
    with _PREWARM_LOCK:
        if _PREWARMED is not None:
            return _PREWARMED
        client = AnalyzerClient(job_timeout=job_timeout, load_timeout=600.0)

        def load():
            try:
                client.start()
            except Exception as exc:          # the session retries on demand
                logger.warning("Analyser prewarm failed: %s", exc)

        threading.Thread(target=load, name="analysis-prewarm", daemon=True).start()
        _PREWARMED = client
        return client


def take_prewarmed():
    """Hand the prewarmed analyser to the session (once)."""
    global _PREWARMED
    with _PREWARM_LOCK:
        client, _PREWARMED = _PREWARMED, None
        return client
