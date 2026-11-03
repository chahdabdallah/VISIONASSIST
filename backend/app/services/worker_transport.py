"""Private JSON-lines transport for a trusted worker subprocess."""

import logging
import os
from pathlib import Path
import queue
import subprocess
import threading

from backend.app.services.worker_protocol import (
    WorkerControlCommand,
    WorkerReply,
    WorkerStartCommand,
)

logger = logging.getLogger(__name__)
MAX_MESSAGE = 65536


class WorkerTransportError(RuntimeError):
    pass


class WorkerPipe:
    def __init__(self, command: list[str], *, cwd: Path, timeout: float = 5):
        if not command or timeout <= 0:
            raise ValueError("A trusted command and positive timeout are required.")

        self.timeout = timeout
        self._lock = threading.RLock()
        self._replies = queue.Queue(maxsize=8)
        self._reader_failed = threading.Event()

        blocked = {"LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "AUTH_JWT_SECRET"}
        environment = {
            key: value for key, value in os.environ.items()
            if key.upper() not in blocked
        }
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["PYTHONUNBUFFERED"] = "1"

        try:
            self.process = subprocess.Popen(
                command,
                cwd=cwd,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
                shell=False,
            )
        except OSError:
            raise WorkerTransportError("Worker launch failed.") from None

        threading.Thread(target=self._read_replies, daemon=True).start()

    def _read_replies(self):
        try:
            while True:
                line = self.process.stdout.readline(MAX_MESSAGE + 1)
                if not line:
                    self._replies.put_nowait(None)
                    return
                if len(line.encode("utf-8")) > MAX_MESSAGE or not line.endswith("\n"):
                    raise ValueError("Invalid worker message")
                self._replies.put_nowait(line)
        except Exception:
            self._reader_failed.set()
            try:
                self._replies.put_nowait(None)
            except queue.Full:
                pass

    def request(
        self,
        command: WorkerStartCommand | WorkerControlCommand,
    ) -> WorkerReply:
        with self._lock:
            if self.process.poll() is not None:
                raise WorkerTransportError("Worker is not running.")

            wire = (
                command.to_private_wire()
                if isinstance(command, WorkerStartCommand)
                else command.model_dump_json()
            )
            if len(wire.encode("utf-8")) > MAX_MESSAGE:
                raise WorkerTransportError("Worker command exceeds size limit.")

            delivery_failed = threading.Event()

            def deliver():
                try:
                    self.process.stdin.write(wire + "\n")
                    self.process.stdin.flush()
                except Exception:
                    delivery_failed.set()
                    try:
                        self._replies.put_nowait(None)
                    except queue.Full:
                        pass

            threading.Thread(target=deliver, daemon=True).start()

            try:
                line = self._replies.get(timeout=self.timeout)
                if (
                    not isinstance(line, str)
                    or delivery_failed.is_set()
                    or self._reader_failed.is_set()
                ):
                    raise ValueError("No valid worker reply")

                reply = WorkerReply.model_validate_json(line)
                if (
                    reply.request_id != command.request_id
                    or reply.session_id != command.session_id
                ):
                    raise ValueError("Worker reply scope mismatch")
            except Exception:
                self.close()
                logger.warning(
                    "worker_control_failed",
                    extra={
                        "session_id": str(command.session_id),
                        "request_id": str(command.request_id),
                    },
                )
                raise WorkerTransportError(
                    "Worker control failed or timed out."
                ) from None

            return reply

    def close(self):
        """Process termination alone does not prove graceful cleanup."""
        with self._lock:
            if self.process.poll() is None:
                try:
                    self.process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=2)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
