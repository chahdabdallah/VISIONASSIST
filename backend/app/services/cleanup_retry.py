"""Bounded background retries for sessions awaiting cleanup."""

import logging
import threading

from sqlalchemy import select

from backend.app.models.identity import Session
from backend.app.services.session_cleanup import complete_session_cleanup

logger = logging.getLogger(__name__)


class SessionCleanupBatch:
    def __init__(
        self, session_factory, *, coordinator, room_admin, batch_size=4,
    ):
        if not 1 <= batch_size <= 20:
            raise ValueError("Cleanup batch size must be between 1 and 20.")
        self.session_factory = session_factory
        self.coordinator = coordinator
        self.room_admin = room_admin
        self.batch_size = batch_size
        self._cursor = None

    def __call__(self):
        with self.session_factory() as db:
            query = select(Session.id, Session.user_id).where(
                Session.status == "stopping",
                Session.stop_requested_at.is_not(None),
            )
            if self._cursor is not None:
                query = query.where(Session.id > self._cursor)

            rows = db.execute(
                query.order_by(Session.id).limit(self.batch_size)
            ).all()

        if not rows:
            self._cursor = None
            return

        for session_id, user_id in rows:
            self._cursor = session_id
            try:
                with self.session_factory() as db:
                    complete_session_cleanup(
                        db, session_id, user_id,
                        coordinator=self.coordinator,
                        room_admin=self.room_admin,
                    )
            except Exception:
                logger.warning(
                    "session_cleanup_retry_failed",
                    extra={"session_id": str(session_id)},
                )


class CleanupRetryLoop:
    def __init__(self, run_batch, *, interval_seconds=5):
        if not 0.1 <= interval_seconds <= 60:
            raise ValueError("Retry interval must be between 0.1 and 60 seconds.")
        self.run_batch = run_batch
        self.interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._control = threading.Lock()
        self._thread = None

    def start(self):
        with self._control:
            if self._thread is not None:
                raise RuntimeError("Cleanup retry loop has already been started.")
            self._thread = threading.Thread(
                target=self._run,
                name="session-cleanup-retry",
                daemon=True,
            )
            self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.run_batch()
            except Exception:
                logger.warning("cleanup_retry_batch_failed")
            if self._stop.wait(self.interval_seconds):
                return

    def stop(self, timeout=15):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                raise RuntimeError("Cleanup retry loop did not stop in time.")
