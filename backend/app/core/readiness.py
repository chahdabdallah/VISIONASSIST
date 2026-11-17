"""Component readiness: what really works, not just "the API process is up".

``/health`` stays a cheap liveness probe (the launcher waits on it).
``/health/ready`` checks every part a voice question needs and returns 503
until all of them are operational.
"""
from __future__ import annotations

import socket
import time
from urllib.parse import urlparse

SPEECH_LOCK = (1129468756, 47)     # held by backend.app.speech.worker
_CACHE_SECONDS = 3.0


def speech_worker_running() -> bool | None:
    """True when the Whisper worker holds its queue lock (None: unknown)."""
    try:
        from sqlalchemy import text

        from database.session import get_engine

        with get_engine().connect() as connection:
            held = connection.scalar(text(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                "AND classid = :a AND objid = :b AND granted"
            ), {"a": SPEECH_LOCK[0], "b": SPEECH_LOCK[1]})
        return bool(held)
    except Exception:
        return None


def database_reachable() -> bool:
    try:
        from sqlalchemy import text

        from database.session import get_engine

        with get_engine().connect() as connection:
            connection.scalar(text("SELECT 1"))
        return True
    except Exception:
        return False


def tcp_reachable(url: str, timeout: float = 0.5) -> bool:
    parsed = urlparse(url)
    port = parsed.port or (443 if parsed.scheme in {"wss", "https"} else 80)
    try:
        with socket.create_connection((parsed.hostname or "127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def vision_report(app) -> dict:
    coordinator = getattr(app.state, "worker_coordinator", None)
    if coordinator is None:
        return {"state": "unavailable", "detail": "no worker coordinator"}
    describe = getattr(coordinator, "describe", None)
    detail = describe() if callable(describe) else {}
    ready = detail.get("active_sessions", 0) > 0 or detail.get("spare_worker") == "running"
    return {"state": "ready" if ready else "starting", **detail}


def readiness_report(app, settings) -> dict:
    now = time.monotonic()
    cached = getattr(app.state, "readiness_cache", None)
    if cached is not None and now - cached[0] < _CACHE_SECONDS:
        return cached[1]
    from backend.app.ai.question_pipeline import ai_service_state

    speech = speech_worker_running()
    components = {
        "database": {"state": "ready" if database_reachable() else "unavailable"},
        "livekit": {"state": "ready" if tcp_reachable(settings.livekit_url) else "unavailable"},
        "speech_to_text": {"state": {True: "ready", False: "unavailable", None: "unknown"}[speech]},
        "question_pipeline": {
            "state": getattr(app.state, "question_pipeline_status", None) or "unavailable",
            "models_warm": bool(getattr(app.state, "question_models_warm", False)),
        },
        "answer_models": {"state": ai_service_state(app, settings)},
        "vision": vision_report(app),
    }
    ready = all(item.get("state") == "ready" for item in components.values())
    report = {"status": "ready" if ready else "not_ready", "components": components}
    app.state.readiness_cache = (now, report)
    return report
