"""Run the private sequential speech worker from repository root."""

import argparse
import logging
import os
from pathlib import Path
import time

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from backend.app.services.audio_storage import PrivateAudioStore, default_audio_root
from backend.app.speech.engine import SpeechConfig
from backend.app.speech.process import SpeechProcess
from backend.app.speech.queue import SpeechQueue
from database.session import get_engine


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
    process = SpeechProcess(config)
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
