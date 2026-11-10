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
from backend.app.ai.retrieval_queue import RetrievalQueue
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
    if pipeline_status != "ready":
        return "starting" if pipeline_status == "starting" else "unavailable"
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
        if not all((model_root / f"{name}.onnx").is_file() for name in (
            "en_US-ljspeech-medium", "fr_FR-mls-medium",
        )):
            state = "degraded"
        else:
            try:
                import piper  # noqa: F401
                state = "ready"
            except ImportError:
                state = "degraded"
    except Exception:
        state = "unavailable"
    app.state.ai_service_health_cache = (now, state)
    return state


@asynccontextmanager
async def question_pipeline(app):
    """Start one in-process durable worker; the DB lease prevents duplicates."""
    settings = get_settings()
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    answer_pipeline = LocalAnswerPipeline(
        factory,
        PrivateAudioStore(default_audio_root()),
        model_directory=_model_directory(settings),
        model_url=settings.model_service_url or "http://127.0.0.1:11434",
        model_name=settings.question_vlm_model,
        model_timeout_seconds=settings.question_answer_timeout_seconds,
        audio_retention_seconds=settings.question_answer_audio_retention_seconds,
    )
    adapter = M2RetrievalAdapter()
    queue = RetrievalQueue(
        factory,
        adapter,
        minimum_score=0.5,
        timeout_seconds=settings.question_evidence_timeout_seconds,
        freshness_seconds=settings.camera_frame_freshness_seconds,
        answer_processor=answer_pipeline,
    )
    stop = asyncio.Event()
    app.state.question_pipeline_status = "starting"

    async def run():
        app.state.question_pipeline_status = "ready"
        while not stop.is_set():
            try:
                worked = await queue.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Question pipeline worker iteration failed; retrying.")
                worked = False
            if not worked:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=0.5)
                except TimeoutError:
                    pass
        app.state.question_pipeline_status = "stopped"

    task = asyncio.create_task(run(), name="visionassist-question-pipeline")
    app.state.question_pipeline_task = task
    logger.info("Persisted visual question pipeline started and ready.")
    try:
        yield
    finally:
        stop.set()
        # Let one in-flight DB/model operation finish so its lease and answer
        # state cannot be torn down mid-transaction.
        await task
        app.state.question_pipeline_task = None
        app.state.question_pipeline_status = "stopped"
        logger.info("Persisted visual question pipeline stopped.")
