"""Console + rotating-file logging for the API process and its workers.

Uvicorn only configures its own access/error loggers, so application messages
(question pipeline stages, retrieval outcomes, worker failures) were silently
dropped. Logs go to ``VISIONASSIST_LOG_DIR`` (default ``<repo>/.local/logs``).
"""

from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def log_directory() -> Path:
    configured = os.environ.get("VISIONASSIST_LOG_DIR")
    root = Path(__file__).resolve().parents[3]
    directory = Path(configured) if configured else root / ".local" / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def configure_logging(filename: str, *, level: str | None = None) -> Path | None:
    """Attach console and file handlers once to the backend/vision loggers."""
    level_name = (level or os.environ.get("VISIONASSIST_LOG_LEVEL", "INFO")).upper()
    formatter = logging.Formatter(_FORMAT)
    path = None
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        path = log_directory() / filename
        handlers.append(logging.handlers.RotatingFileHandler(
            path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8",
        ))
    except OSError:
        path = None
    for name in ("backend", "vision", "database"):
        logger = logging.getLogger(name)
        if getattr(logger, "_visionassist_configured", False):
            continue
        logger.setLevel(getattr(logging, level_name, logging.INFO))
        for handler in handlers:
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        # Keep propagation: the root logger normally has no handlers under
        # uvicorn (no duplicates) and test log capture relies on it.
        logger._visionassist_configured = True
    return path
