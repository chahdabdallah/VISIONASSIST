"""Single-process development coordinator for existing VisionWorker.

No heavyweight vision imports at backend startup; no credentials sent to clients.
Run FastAPI with ONE worker, no --reload for live verification. Distributed
worker orchestration and crash reconciliation require a durable coordinator.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass, field
from types import SimpleNamespace
from uuid import UUID

log = logging.getLogger(__name__)


class WorkerBusy(RuntimeError):
    pass


@dataclass
class Handle:
    session_id: UUID
    state: str = "starting"
    health: dict = field(default_factory=dict)
    loop: asyncio.AbstractEventLoop | None = None
    signal: asyncio.Event | None = None
    thread: threading.Thread | None = None
    ready: threading.Event = field(default_factory=threading.Event)
    exited: threading.Event = field(default_factory=threading.Event)
    error_category: str | None = None


class LocalWorkerCoordinator:
    def __init__(self):
        self._lock = threading.RLock()
        self._handles: dict[UUID, Handle] = {}

    @staticmethod
    def _main(handle: Handle, token: str, server_url: str):
        async def work():
            # Import only in the worker thread: FastAPI startup stays lightweight.
            from vision.worker import VisionWorker

            worker = VisionWorker(SimpleNamespace(max_queue_size=30, sampling_fps=1.0, livekit_url=server_url))
            handle.loop = asyncio.get_running_loop()
            handle.signal = asyncio.Event()
            try:
                await worker.start()
                await worker.start_session(handle.session_id, token=token)
                handle.state = "running"
                handle.health = worker.get_health()
                handle.ready.set()
                while not handle.signal.is_set():
                    try:
                        await asyncio.wait_for(handle.signal.wait(), timeout=0.5)
                    except asyncio.TimeoutError:
                        handle.health = worker.get_health()
            except BaseException as exc:
                handle.error_category = type(exc).__name__
                handle.state = "failed"
                handle.ready.set()
                log.exception("Vision worker failed for session %s", handle.session_id)
            finally:
                try:
                    await worker.stop()
                except Exception as exc:
                    handle.error_category = type(exc).__name__
                    handle.state = "failed"
                else:
                    if handle.state != "failed":
                        handle.state = "stopped"
                handle.health = worker.get_health()
                handle.exited.set()
        try:
            asyncio.run(work())
        except BaseException as exc:
            handle.error_category = type(exc).__name__
            handle.state = "failed"
            handle.ready.set()
            handle.exited.set()

    def start(self, session_id: UUID, token: str, server_url: str, timeout: float = 20) -> dict:
        if not token or not server_url:
            raise ValueError("Authorized worker token and URL required")
        with self._lock:
            existing = self._handles.get(session_id)
            if existing and not existing.exited.is_set():
                raise WorkerBusy("Worker already starting or running for this session")
            handle = Handle(session_id=session_id)
            self._handles[session_id] = handle
            handle.thread = threading.Thread(target=self._main, args=(handle, token, server_url),
                                             name=f"vision-{session_id}", daemon=True)
            handle.thread.start()
        if not handle.ready.wait(timeout=timeout):
            self.stop(session_id)
            raise TimeoutError("Worker start timed out")
        if handle.state != "running":
            raise RuntimeError(f"Worker failed to start ({handle.error_category or 'unknown'})")
        return self.health(session_id)

    def stop(self, session_id: UUID, timeout: float = 15) -> bool:
        with self._lock:
            handle = self._handles.get(session_id)
            if handle is None:
                return False  # No LOCAL worker known; not evidence another host stopped.
            if handle.exited.is_set():
                return handle.state == "stopped"
            handle.state = "stopping"
            if handle.loop is not None and handle.signal is not None:
                try:
                    handle.loop.call_soon_threadsafe(handle.signal.set)
                except RuntimeError:
                    pass
        if not handle.exited.wait(timeout=timeout):
            raise TimeoutError("Worker did not confirm shutdown")
        if handle.state != "stopped":
            raise RuntimeError(f"Worker shutdown failed ({handle.error_category or 'unknown'})")
        return True

    def health(self, session_id: UUID) -> dict | None:
        with self._lock:
            handle = self._handles.get(session_id)
            if not handle:
                return None
            return {"state": handle.state, "last_error_category": handle.error_category,
                    **dict(handle.health)}

    def stop_all(self):
        with self._lock:
            ids = list(self._handles)
        for session_id in ids:
            try:
                self.stop(session_id, timeout=10)
            except Exception:
                log.error("Worker shutdown did not finish for %s", session_id)


coordinator = LocalWorkerCoordinator()


# ---- Develop branch subprocess/pipe coordinator; retained for existing callers ----
"""Windows worker coordination. Real M2 adapter remains an integration gate."""

from pathlib import Path
import logging
import os
import threading
import uuid

from backend.app.services.worker_protocol import (
    WorkerControlCommand,
    WorkerReply,
    WorkerStartCommand,
)
from backend.app.services.worker_transport import (
    WorkerPipe,
    WorkerTransportError,
    WorkerTransportTimeout,
)


logger = logging.getLogger(__name__)


class WorkerCoordinatorError(RuntimeError):
    pass


class SessionClaim:
    """Hold an OS lock for the lifetime of one session's worker."""
    def __init__(self, path: Path):
        import msvcrt

        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = path.open("a+b")
        self.file.seek(0, 2)
        if self.file.tell() == 0:
            self.file.write(b"0")
            self.file.flush()
        self.file.seek(0)

        try:
            msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self.file.close()
            raise WorkerCoordinatorError(
                "Another coordinator owns this session."
            ) from None

    def close(self):
        if not self.file.closed:
            import msvcrt
            self.file.seek(0)
            try:
                msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            finally:
                self.file.close()


class WorkerCoordinator:
    # A spare worker is launched this long after a session's worker stops, so
    # its model loading never competes with a session that is still closing.
    SPARE_RELAUNCH_DELAY_SECONDS = 3.0

    def __init__(self, pipe_factory, *, lock_directory: Path | None = None,
                 keep_spare: bool = False):
        self._factory = pipe_factory
        self._lock = threading.RLock()
        self._workers = {}
        self._credential_refresh_at = {}
        self._terminal = {}
        self._closed = False
        self._directory = lock_directory or (
            Path(os.environ.get("LOCALAPPDATA", Path.home()))
            / "VISIONASSIST" / "worker-locks"
        )
        # One idle worker process, started before any session, loads the
        # OCR/detection models in advance (minutes on a busy laptop). A new
        # session takes it, so its first question is answered instantly.
        self._keep_spare = keep_spare
        self._spare = None
        if keep_spare:
            self._schedule_spare(0.0)

    # ---------------------------------------------------------- spare worker
    def _schedule_spare(self, delay):
        if not self._keep_spare:
            return
        timer = threading.Timer(delay, self._launch_spare)
        timer.daemon = True
        timer.start()

    def _launch_spare(self):
        with self._lock:
            if self._closed or not self._keep_spare:
                return
            if self._spare is not None and self._spare.process.poll() is None:
                return
            if self._workers:
                # Never load a second model set beside a live session; the
                # spare is relaunched when that session stops.
                return
            try:
                self._spare = self._factory()
                logger.info("Spare vision worker started; models load before the next session.")
            except Exception as exc:
                self._spare = None
                logger.warning("Spare vision worker could not start: %s", type(exc).__name__)

    def describe(self) -> dict:
        """Process-level view for /health/ready (no session data)."""
        with self._lock:
            spare = self._spare
            return {
                "active_sessions": sum(
                    1 for pipe, _ in self._workers.values() if pipe.process.poll() is None
                ),
                "spare_worker": (
                    "running" if spare is not None and spare.process.poll() is None
                    else "absent"
                ),
            }

    def _take_spare(self):
        spare, self._spare = self._spare, None
        if spare is None:
            return None
        if spare.process.poll() is None:
            return spare
        try:
            spare.close()
        except Exception:
            pass
        return None

    def _discard(self, session_id):
        pipe, claim = self._workers[session_id]
        pipe.close()
        # Never release ownership while the known child is still running.
        if pipe.process.poll() is None:
            raise WorkerCoordinatorError("Worker termination is unconfirmed.")
        claim.close()
        del self._workers[session_id]
        self._credential_refresh_at.pop(session_id, None)
        if not self._workers:
            self._schedule_spare(self.SPARE_RELAUNCH_DELAY_SECONDS)

    def start(self, command: WorkerStartCommand) -> WorkerReply:
        """Caller must hold the DB session lock and authorize current state."""
        with self._lock:
            if self._closed:
                raise WorkerCoordinatorError("Coordinator is shut down.")
            if command.session_id in self._terminal:
                raise WorkerCoordinatorError("Stopped session cannot restart.")

            existing = self._workers.get(command.session_id)
            if existing:
                pipe, _ = existing
                if pipe.process.poll() is None:
                    return self.refresh(command)
                self._discard(command.session_id)

            claim = SessionClaim(
                self._directory / f"{command.session_id}.lock"
            )
            pipe = None
            try:
                pipe = self._take_spare() or self._factory()
                reply = pipe.request(command)
                if reply.state not in {"starting", "ready", "processing"}:
                    raise WorkerCoordinatorError("Worker rejected startup.")
            except Exception:
                if pipe is not None:
                    pipe.close()
                    if pipe.process.poll() is None:
                        # Retain ownership until shutdown can be confirmed.
                        self._workers[command.session_id] = (pipe, claim)
                        raise WorkerCoordinatorError(
                            "Worker termination is unconfirmed."
                        ) from None
                claim.close()
                raise WorkerCoordinatorError("Worker startup failed.") from None

            self._workers[command.session_id] = (pipe, claim)
            self._schedule_refresh(command)
            return reply

    def ensure(self, command: WorkerStartCommand) -> WorkerReply:
        """Ensure an authorized active session still owns a live child.

        Camera resume calls this path. It intentionally avoids a synchronous
        status round-trip when the existing child is busy doing inference.
        """
        with self._lock:
            existing = self._workers.get(command.session_id)
            if existing is not None and existing[0].process.poll() is None:
                return WorkerReply(
                    request_id=command.request_id,
                    session_id=command.session_id,
                    state="processing",
                )
            return self.start(command)

    def _schedule_refresh(self, command):
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        remaining = (command.expires_at - now).total_seconds()
        self._credential_refresh_at[command.session_id] = (
            now + timedelta(seconds=max(1, remaining / 2))
        )

    def renewal_candidates(self, *, limit=4):
        from datetime import datetime, timezone

        if not 1 <= limit <= 20:
            raise ValueError("Invalid credential renewal batch size.")
        with self._lock:
            if self._closed:
                return []
            now = datetime.now(timezone.utc)
            due = [
                (when, session_id)
                for session_id, when in self._credential_refresh_at.items()
                if when <= now
                and session_id in self._workers
                and session_id not in self._terminal
            ]
            due.sort(key=lambda item: (item[0], str(item[1])))
            return [session_id for _, session_id in due[:limit]]

    def refresh(self, command: WorkerStartCommand) -> WorkerReply:
        """Caller must authorize current DB state under its session row lock."""
        with self._lock:
            if self._closed or command.session_id in self._terminal:
                raise WorkerCoordinatorError("Worker credentials cannot be renewed.")
            existing = self._workers.get(command.session_id)
            if existing is None:
                raise WorkerCoordinatorError("No worker exists to renew.")
            pipe, _ = existing
            if pipe.process.poll() is not None:
                self._discard(command.session_id)
                # Credential renewal is also the watchdog. A crashed worker
                # is replaced while the database-authorized session is live.
                return self.start(command)
            try:
                reply = pipe.request(command)
            except WorkerTransportTimeout:
                # Inference can briefly starve the Python control loop. Keep
                # the known-live child and retry renewal on the next batch.
                raise WorkerCoordinatorError("Worker renewal was delayed.") from None
            except WorkerTransportError:
                self._discard(command.session_id)
                return self.start(command)
            if reply.state not in {
                "starting", "ready", "processing", "degraded",
            }:
                raise WorkerCoordinatorError("Worker rejected credential renewal.")
            self._schedule_refresh(command)
            return reply

    def status(self, session_id: uuid.UUID) -> WorkerReply:
        with self._lock:
            command = WorkerControlCommand(action="status", session_id=session_id)
            if session_id in self._terminal:
                return self._terminal[session_id].model_copy(
                    update={"request_id": command.request_id}
                )

            existing = self._workers.get(session_id)
            if existing is None:
                return WorkerReply(
                    request_id=command.request_id,
                    session_id=session_id,
                    state="unavailable",
                )

            pipe, _ = existing
            try:
                return pipe.request(command)
            except WorkerTransportTimeout:
                return WorkerReply(
                    request_id=command.request_id,
                    session_id=session_id,
                    state="degraded",
                )
            except WorkerTransportError:
                self._discard(session_id)
                return WorkerReply(
                    request_id=command.request_id,
                    session_id=session_id,
                    state="error",
                )

    def stop(self, session_id: uuid.UUID) -> WorkerReply:
        with self._lock:
            command = WorkerControlCommand(action="stop", session_id=session_id)
            previous = self._terminal.get(session_id)
            if previous is not None:
                return previous.model_copy(
                    update={"request_id": command.request_id}
                )

            # Reserve terminal state before delivery: late starts are denied.
            reply = WorkerReply(
                request_id=command.request_id,
                session_id=session_id,
                state="unavailable",
                cleanup_complete=False,
            )
            self._terminal[session_id] = reply

            if session_id in self._workers:
                pipe, _ = self._workers[session_id]
                try:
                    reply = pipe.request(command)
                    if reply.state != "stopped" or not reply.cleanup_complete:
                        reply = WorkerReply(
                            request_id=command.request_id,
                            session_id=session_id,
                            state="error",
                            cleanup_complete=False,
                        )
                except WorkerTransportError:
                    reply = WorkerReply(
                        request_id=command.request_id,
                        session_id=session_id,
                        state="error",
                        cleanup_complete=False,
                    )
                finally:
                    self._discard(session_id)

            self._terminal[session_id] = reply
            return reply

    def shutdown(self):
        with self._lock:
            self._closed = True
            spare, self._spare = self._spare, None
            if spare is not None:
                try:
                    spare.close()
                except Exception:
                    pass
            for session_id in list(self._workers):
                self.stop(session_id)

from fastapi import Request


def get_worker_coordinator(request: Request):
    return getattr(request.app.state, "worker_coordinator", None)

