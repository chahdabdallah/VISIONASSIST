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
