"""Run persisted question retrieval, local visual answers, and spoken output."""

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import urllib.request

from sqlalchemy.orm import sessionmaker

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline
from backend.app.ai.m2_retrieval_adapter import M2RetrievalAdapter
from backend.app.ai.pipeline_monitor import PipelineMonitor
from backend.app.ai.retrieval_queue import RetrievalQueue
from backend.app.ai.runtime_limits import BoundedStageRunner
from backend.app.core.config import get_settings
from backend.app.services.audio_storage import (
    PrivateAudioStore,
    default_audio_root,
)
from database.session import get_engine


logger = logging.getLogger(__name__)


def _model_directory(settings):
    configured = settings.question_model_directory or os.environ.get(
        "VISIONASSIST_MODEL_DIRECTORY",
    )
    if configured:
        return Path(configured).expanduser()
    return (
        Path(os.environ.get("USERPROFILE", Path.home()))
        / "Desktop" / "VISIONASSIST-ai-models"
    )


def ai_service_state(app, settings):
    """Report readiness only when the queue, local VLM, and voices exist."""
    pipeline_status = getattr(app.state, "question_pipeline_status", None)
    if pipeline_status not in {"ready", "starting"}:
        return "unavailable"
    state = _model_service_state(app, settings)
    # Models present but still warming up: "starting", never "ready".
    if state == "ready" and pipeline_status == "starting":
        return "starting"
    return state


def _model_service_state(app, settings):
    now = datetime.now(timezone.utc).timestamp()
    cached = getattr(app.state, "ai_service_health_cache", None)
    if cached is not None and now - cached[0] < 5:
        return cached[1]
    state = "unavailable"
    try:
        with urllib.request.urlopen(
            f"{(settings.model_service_url or 'http://127.0.0.1:11434').rstrip('/')}/api/tags",
            timeout=0.5,
        ) as response:
            model_payload = json.loads(response.read(256 * 1024))
        available = {
            item.get("name")
            for item in model_payload.get("models", [])
            if isinstance(item, dict)
        }
        if settings.question_vlm_model not in available:
            app.state.ai_service_health_cache = (now, state)
            return state
        model_root = _model_directory(settings) / "piper"
        from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline

        if not all(
            any((model_root / f"{name}.onnx").is_file() for name in names)
            for names in LocalAnswerPipeline.VOICES.values()
        ):
            state = "degraded"
        else:
            try:
                import piper  # noqa: F401
                state = "ready"
            except ImportError:
                state = "degraded"
        if state == "ready":
            # A voice question also needs the Whisper worker to be running.
            from backend.app.core.readiness import speech_worker_running

            if speech_worker_running() is False:
                state = "degraded"
    except Exception:
        state = "unavailable"
    app.state.ai_service_health_cache = (now, state)
    return state


def _fast_visual_engine():
    """Ollama's llama-server with a small image budget (~3x faster), if found."""
    try:
        from backend.app.ai.vlm_server import get_engine

        return get_engine()
    except Exception as exc:
        logger.warning("Fast visual model unavailable: %s", type(exc).__name__)
        return None


async def _warm_up_models(answer_pipeline, adapter, app=None):
    """Load Piper, the visual model and the search model before questions.

    Each step is optional: a failure only means the first question pays the
    loading time, never a failed question.
    """
    import time

    from backend.app.ai.isolated_tts import warm_up_tts

    from backend.app.core.memory import available_memory_gb, vlm_can_stay_resident

    steps = [("speech synthesis", lambda: warm_up_tts(answer_pipeline.model_directory))]
    if vlm_can_stay_resident():
        steps.append(
            ("visual answer model", lambda: asyncio.to_thread(answer_pipeline.warm_up_model))
        )
    else:
        # On a 16 GB laptop the resident VLM starves the vision analyser and
        # every question stalls; it is loaded on demand only.
        available = available_memory_gb()
        logger.info(
            "Visual answer model not preloaded: %s GB RAM available; it loads on demand.",
            "unknown" if available is None else f"{available:.1f}",
        )
    steps.append(("semantic search", lambda: asyncio.to_thread(adapter.warm_up)))
    try:
        await _run_warm_up_steps(steps)
    finally:
        # Readiness is reported only once the models were loaded (or a load
        # attempt finished), never while Piper/search are still loading.
        if app is not None:
            app.state.question_models_warm = True


async def _run_warm_up_steps(steps):
    import time

    for name, step in steps:
        started = time.monotonic()
        try:
            await step()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Warm-up of %s skipped: %s", name, type(exc).__name__)
        else:
            logger.info("Warm-up of %s finished in %.1f s", name, time.monotonic() - started)


@asynccontextmanager
async def question_pipeline(app):
    """Start one in-process durable worker; the DB lease prevents duplicates."""
    settings = get_settings()
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    monitor = PipelineMonitor()
    stage_runner = BoundedStageRunner(
        max_parallel=getattr(settings, "question_ai_max_parallel", 1),
        max_pending=getattr(settings, "question_ai_max_pending", 4),
        on_metric=monitor.record_stage,
    )
    answer_pipeline = LocalAnswerPipeline(
        factory,
        PrivateAudioStore(default_audio_root()),
        model_directory=_model_directory(settings),
        model_url=settings.model_service_url or "http://127.0.0.1:11434",
        model_name=settings.question_vlm_model,
        model_timeout_seconds=settings.question_answer_timeout_seconds,
        audio_retention_seconds=settings.question_answer_audio_retention_seconds,
        stage_runner=stage_runner,
        fast_engine=_fast_visual_engine(),
    )
    adapter = M2RetrievalAdapter()
    queue = RetrievalQueue(
        factory,
        adapter,
        minimum_score=0.5,
        timeout_seconds=settings.question_evidence_timeout_seconds,
        freshness_seconds=settings.camera_frame_freshness_seconds,
        answer_processor=answer_pipeline,
        stage_runner=stage_runner,
    )
    stop = asyncio.Event()
    app.state.question_pipeline_health = monitor
    app.state.question_stage_runner = stage_runner
    app.state.question_pipeline_status = "starting"
    app.state.question_models_warm = False

    def current_status():
        return monitor.status if app.state.question_models_warm else "starting"

    async def run():
        app.state.question_pipeline_status = current_status()
        while not stop.is_set():
            try:
                worked = await queue.run_once()
                monitor.record_success(worked=worked)
            except asyncio.CancelledError:
                raise
            except Exception:
                monitor.record_failure()
                logger.warning("Question pipeline worker iteration failed; retrying.")
                worked = False
            app.state.question_pipeline_status = current_status()
            if not worked:
                try:
                    await asyncio.wait_for(
                        stop.wait(), timeout=monitor.next_poll_delay(),
                    )
                except TimeoutError:
                    pass
        app.state.question_pipeline_status = "stopped"

    async def index_meaning():
        """Background "search by meaning" indexing with the API's encoder.

        Paused while the detailed-description model runs, so it never takes
        CPU from a description.
        """
        engine = getattr(answer_pipeline, "fast_engine", None)
        while not stop.is_set():
            delay = 5.0
            busy = engine is not None and getattr(engine, "_process", None) is not None
            if app.state.question_models_warm and not busy and hasattr(adapter, "index_missing_embeddings"):
                try:
                    if await asyncio.to_thread(adapter.index_missing_embeddings, 6):
                        delay = 1.0            # more to do: continue soon
                except Exception as exc:
                    logger.debug("Meaning index skipped: %s", type(exc).__name__)
                    delay = 30.0
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                pass

    task = asyncio.create_task(run(), name="visionassist-question-pipeline")
    index_task = asyncio.create_task(index_meaning(), name="visionassist-meaning-index")
    app.state.question_pipeline_task = task
    warm_task = asyncio.create_task(
        _warm_up_models(answer_pipeline, adapter, app), name="visionassist-model-warm-up",
    )
    logger.info("Persisted visual question pipeline started; models are warming up.")
    try:
        yield
    finally:
        stop.set()
        # Stop helper processes first so a warm-up still loading ends now.
        if hasattr(adapter, "close"):
            await asyncio.to_thread(adapter.close)
        warm_task.cancel()
        index_task.cancel()
        await asyncio.gather(warm_task, index_task, return_exceptions=True)
        # Let one in-flight DB/model operation finish so its lease and answer
        # state cannot be torn down mid-transaction.
        await task
        app.state.question_pipeline_task = None
        app.state.question_pipeline_status = "stopped"
        app.state.question_pipeline_health = monitor
        app.state.question_stage_runner = None
        logger.info("Persisted visual question pipeline stopped.")
