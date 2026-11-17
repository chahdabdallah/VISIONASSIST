"""Private control adapter around Member 2's existing VisionWorker."""

import asyncio
import logging
import json
from datetime import datetime, timezone

from backend.app.services.worker_protocol import (
    WorkerControlCommand,
    WorkerReply,
    WorkerStartCommand,
)


class VisionWorkerAdapter:
    def __init__(self, factory):
        self.factory = factory
        self.worker = None
        self.credential = None
        self.session_id = None
        self.connection_task = None
        self.terminal = False
        self.cleanup_complete = False

    def reply(self, command, state, **fields):
        return WorkerReply(
            request_id=command.request_id,
            session_id=command.session_id,
            state=state,
            **fields,
        )

    async def connect(self, command):
        async def token_provider():
            credential = self.credential
            if (
                self.terminal
                or credential is None
                or credential.expires_at <= datetime.now(timezone.utc)
            ):
                raise RuntimeError("Worker credential is unavailable.")
            return credential.access_token.get_secret_value()

        await asyncio.wait_for(
            self.worker.start_session(
                command.session_id,
                room_name=command.room_name,
                token_provider=token_provider,
            ),
            timeout=20,
        )

    async def stop(self):
        self.terminal = True
        if self.connection_task is not None:
            self.connection_task.cancel()
            await asyncio.gather(
                self.connection_task, return_exceptions=True,
            )
        if self.worker is None:
            return False

        try:
            await asyncio.wait_for(self.worker.stop(), timeout=5)
            self.cleanup_complete = (
                self.worker.subscriber is None
                and self.worker.buffer.is_closed
                and self.worker.buffer.size == 0
                and self.worker.state.value == "stopped"
            )
        except Exception:
            self.cleanup_complete = False
        return self.cleanup_complete

    async def handle(self, command):
        if isinstance(command, WorkerStartCommand):
            if self.terminal:
                return self.reply(command, "error")
            if self.session_id is not None:
                if (
                    self.session_id != command.session_id
                    or command.livekit_url != self.credential.livekit_url
                    or command.expires_at < self.credential.expires_at
                ):
                    return self.reply(command, "error")
                self.credential = command
                return self.status(command)

            self.credential = command
            self.session_id = command.session_id
            try:
                self.worker = self.factory(command)
                await self.worker.start()
                self.connection_task = asyncio.create_task(
                    self.connect(command)
                )
            except Exception:
                await self.stop()
                return self.reply(command, "error")
            return self.reply(command, "starting")

        if self.session_id != command.session_id:
            return self.reply(command, "unavailable")

        if command.action == "stop":
            cleaned = await self.stop()
            return self.reply(
                command,
                "stopped" if cleaned else "error",
                cleanup_complete=cleaned,
            )
        return self.status(command)

    def status(self, command):
        if self.terminal:
            return self.reply(
                command,
                "stopped" if self.cleanup_complete else "error",
                cleanup_complete=self.cleanup_complete,
            )
        if self.worker is None:
            return self.reply(command, "unavailable")

        if self.connection_task is not None and self.connection_task.done():
            if (
                self.connection_task.cancelled()
                or self.connection_task.exception() is not None
            ):
                return self.reply(command, "error")

        health = self.worker.get_health()
        if (
            health.get("session_id") not in (None, str(self.session_id))
            or health.get("room_name") not in (
                None, f"visionassist_{self.session_id}"
            )
        ):
            return self.reply(command, "error")

        connection = health.get("connection_state")
        state = {
            "connected": "ready",
            "connecting": "starting",
            "reconnecting": "degraded",
            "disconnected": "degraded",
            "failed": "error",
            "stopped": "error",
        }.get(connection, "starting")
        processing_state = health.get("processing_state")
        analysis = self._analysis_state(health)
        # "processing" means frames are really analysed (OCR + detection),
        # not just received and saved. While the models load the worker is
        # "ready" (connected, saving frames); a failed analyser is "degraded".
        if state == "ready" and processing_state == "running" and analysis in {"ready", "in_process"}:
            state = "processing"
        elif state in {"ready", "processing"} and (
            processing_state == "degraded" or analysis in {"restarting", "unavailable"}
        ):
            state = "degraded"

        received_at = None
        timestamp = health.get("last_received_at")
        if timestamp is not None:
            try:
                received_at = datetime.fromisoformat(timestamp)
                if received_at.utcoffset() is None:
                    received_at = None
            except (TypeError, ValueError):
                received_at = None

        publisher = health.get("publisher_identity")
        received = (
            state in {"ready", "processing", "degraded"}
            and publisher == f"camera_{self.session_id}"
            and health.get("frames_received", 0) > 0
            and received_at is not None
        )
        return self.reply(
            command,
            state,
            camera_frame_received=received,
            camera_publisher_identity=publisher if received else None,
            last_received_at=received_at if received else None,
            queue_depth=health.get("queue_depth", 0),
            processed_frame_count=health.get("frames_analysed", 0),
            saved_frame_count=health.get("frames_persisted", 0),
            analysis_state=analysis,
            last_processed_at=self._processed_at(health),
        )

    @staticmethod
    def _analysis_state(health):
        process = health.get("analysis_process")
        if process is None:
            # Injected in-process services (tests); analysis runs inline.
            return "in_process" if health.get("processing_state") else None
        state = process.get("state") if isinstance(process, dict) else None
        if state == "ready":
            if not (process.get("ocr_ready") or process.get("detector_ready")):
                return "unavailable"          # loaded, but neither model works
            return "ready"
        if state in {"loading", "stopped"}:
            return "loading"
        if state == "restarting":
            return "restarting"
        return "unavailable"

    @staticmethod
    def _processed_at(health):
        timestamp = health.get("last_processed_at")
        if timestamp is None:
            return None
        try:
            value = datetime.fromisoformat(timestamp)
        except (TypeError, ValueError):
            return None
        return value if value.utcoffset() is not None else None


def real_worker_factory(command):
    import os

    from vision.config.settings import VisionSettings
    from vision.worker import VisionWorker

    database_url = (
        os.environ.get("VISION_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
    )
    if not database_url:
        raise RuntimeError("Shared worker database configuration is required.")

    os.environ["VISION_DATABASE_URL"] = database_url
    os.environ["DATABASE_URL"] = database_url
    os.environ["VISION_LIVEKIT_URL"] = command.livekit_url
    os.environ["VISION_WORKER_IDENTITY"] = command.participant_identity
    return VisionWorker(VisionSettings.from_env())


def _prewarm_analysis():
    """Load OCR/detection while this (spare) worker waits for its session."""
    import os

    if os.environ.get("VISION_PREWARM_ANALYZER", "1").strip().lower() in {"0", "false", "no"}:
        return
    enabled = {
        name: os.environ.get(name, "false").strip().lower() == "true"
        for name in ("VISION_OCR_ENABLED", "VISION_DETECTION_ENABLED")
    }
    if not any(enabled.values()):
        return
    # The analysis process reads VisionSettings, which requires the values
    # real_worker_factory only sets once a session starts. Provide them now
    # (the analyser itself never connects to LiveKit or uses the identity).
    database_url = os.environ.get("VISION_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if database_url:
        os.environ.setdefault("VISION_DATABASE_URL", database_url)
    os.environ.setdefault(
        "VISION_LIVEKIT_URL", os.environ.get("LIVEKIT_URL") or "ws://127.0.0.1:7880",
    )
    os.environ.setdefault("VISION_WORKER_IDENTITY", "vision_prewarm")
    try:
        from vision.analysis.analyzer_process import prewarm

        prewarm()
    except Exception as exc:                 # never block the control channel
        logging.getLogger(__name__).warning("Analysis prewarm skipped: %s", exc)


async def serve(input_stream, output_stream, factory=real_worker_factory):
    if factory is real_worker_factory:
        _prewarm_analysis()
    adapter = VisionWorkerAdapter(factory)
    try:
        while True:
            line = await asyncio.to_thread(input_stream.readline, 65537)
            if not line:
                break
            if len(line) > 65536 or not line.endswith(b"\n"):
                raise ValueError("Invalid private control message.")

            payload = json.loads(line)
            command_type = (
                WorkerStartCommand
                if payload.get("action") == "start"
                else WorkerControlCommand
            )
            command = command_type.model_validate(payload)
            reply = await adapter.handle(command)
            output_stream.write(
                (reply.model_dump_json() + "\n").encode("utf-8")
            )
            output_stream.flush()
            if command.action == "stop" and reply.cleanup_complete:
                break
    finally:
        await adapter.stop()


def main():
    import contextlib
    import sys

    # Reserve stdout exclusively for protocol replies; diagnostics go to
    # stderr, which the backend writes to .local/logs/vision-worker-*.log.
    import logging

    logging.basicConfig(
        level=logging.INFO, stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    import faulthandler

    # A native crash or hang leaves a stack trace in the worker log.
    faulthandler.enable(file=sys.stderr)
    output = sys.stdout.buffer
    try:
        with contextlib.redirect_stdout(sys.stderr):
            asyncio.run(serve(sys.stdin.buffer, output))
    except KeyboardInterrupt:
        pass
    except Exception:
        print("Private vision worker adapter stopped.", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
