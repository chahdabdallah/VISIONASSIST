"""Windows worker coordination. Real M2 adapter remains an integration gate."""

from pathlib import Path
import os
import threading
import uuid

from backend.app.services.worker_protocol import (
    WorkerControlCommand,
    WorkerReply,
    WorkerStartCommand,
)
from backend.app.services.worker_transport import WorkerPipe, WorkerTransportError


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
    def __init__(self, pipe_factory, *, lock_directory: Path | None = None):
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

    def _discard(self, session_id):
        pipe, claim = self._workers[session_id]
        pipe.close()
        # Never release ownership while the known child is still running.
        if pipe.process.poll() is None:
            raise WorkerCoordinatorError("Worker termination is unconfirmed.")
        claim.close()
        del self._workers[session_id]
        self._credential_refresh_at.pop(session_id, None)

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
                pipe = self._factory()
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
                raise WorkerCoordinatorError("Worker is no longer running.")
            try:
                reply = pipe.request(command)
            except WorkerTransportError:
                self._discard(command.session_id)
                raise WorkerCoordinatorError("Worker renewal failed.") from None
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
            for session_id in list(self._workers):
                self.stop(session_id)

from fastapi import Request


def get_worker_coordinator(request: Request):
    return getattr(request.app.state, "worker_coordinator", None)
