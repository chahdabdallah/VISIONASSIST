"""Run the private sequential speech worker from repository root."""

import argparse
import json
import logging
import os
from pathlib import Path
import time
import urllib.request

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from backend.app.services.audio_storage import PrivateAudioStore, default_audio_root
from backend.app.speech.engine import SpeechConfig
from backend.app.speech.process import SpeechProcess
from backend.app.speech.queue import SpeechQueue
from database.session import get_engine


logger = logging.getLogger(__name__)


def release_visual_answer_model():
    """Best-effort RAM handoff from Ollama to the Whisper child process."""
    base_url = os.environ.get("MODEL_SERVICE_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.environ.get("QUESTION_VLM_MODEL", "qwen2.5vl:3b").strip()
    if not model:
        return
    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=json.dumps({"model": model, "keep_alive": 0}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read(64 * 1024)
    except Exception as exc:
        # Ollama may not be running yet.  Speech transcription remains useful,
        # and the answer stage will report its own readiness accurately.
        logger.warning(
            "Could not release the idle visual answer model before transcription: %s",
            type(exc).__name__,
        )


def main():
    load_dotenv(".env")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--model-dir",
        default=os.environ.get("STT_MODEL_DIRECTORY"),
    )
    parser.add_argument("--cpu-threads", type=int, default=4)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not args.model_dir:
        parser.error("Set STT_MODEL_DIRECTORY or supply --model-dir.")

    config = SpeechConfig(Path(args.model_dir), cpu_threads=args.cpu_threads)
    engine = get_engine()
    factory = sessionmaker(engine, expire_on_commit=False)
    process = SpeechProcess(config, before_start=release_visual_answer_model)
    store = PrivateAudioStore(default_audio_root())
    queue = SpeechQueue(factory, process, store)

    # Dedicated connection: the lock lasts for this worker's lifetime.
    with engine.connect().execution_options(
        isolation_level="AUTOCOMMIT",
    ) as lock_connection:
        acquired = lock_connection.scalar(text(
            "SELECT pg_try_advisory_lock(1129468756, 47)"
        ))
        if not acquired:
            print("Another speech worker already owns this database queue.")
            process.close()
            return 2

        backend_pid = lock_connection.scalar(text("SELECT pg_backend_pid()"))

        def ensure_lock():
            if lock_connection.invalidated:
                raise RuntimeError("Speech worker lock connection lost.")
            current_pid = lock_connection.scalar(
                text("SELECT pg_backend_pid()")
            )
            if current_pid != backend_pid:
                raise RuntimeError("Speech worker lock connection changed.")

        # Verify ownership during inference as well as between jobs.
        original_authorized = queue.authorized

        def authorized(job):
            ensure_lock()
            return original_authorized(job)

        queue.authorized = authorized

        print(
            "Speech worker started; private audio/transcripts are not logged.",
            flush=True,
        )
        started = time.monotonic()
        try:
            process.warm_up()
            logger.info("Whisper loaded and warmed up in %.1f s.", time.monotonic() - started)
        except Exception as exc:
            # The first question will load it instead.
            logger.warning("Whisper warm-up skipped: %s", getattr(exc, "code", type(exc).__name__))
        try:
            while True:
                ensure_lock()
                queue.reconcile_pending()
                processed = queue.run_once()
                if args.once:
                    return 0
                if not processed:
                    time.sleep(0.5)
        finally:
            process.close()
            # Never return a connection holding a session lock to the pool.
            try:
                lock_connection.execute(text(
                    "SELECT pg_advisory_unlock(1129468756, 47)"
                ))
            except Exception:
                lock_connection.invalidate()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Speech worker stopped.")
        raise SystemExit(130)
    except Exception:
        print("Speech worker stopped after an error; check configuration and services.")
        raise SystemExit(1)
