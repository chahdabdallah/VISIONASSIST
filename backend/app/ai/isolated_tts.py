"""Isolate Piper synthesis so timeouts can terminate native inference."""

import asyncio
import multiprocessing
import time
from pathlib import Path

MAX_AUDIO_BYTES = 10 * 1024 * 1024


def _piper_worker(connection, model_directory, segments):
    try:
        from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline

        pipeline = LocalAnswerPipeline.__new__(LocalAnswerPipeline)
        pipeline.model_directory = Path(model_directory)
        pipeline._voices = {}
        pipeline._speech_segments = lambda *args: segments

        wav_bytes = pipeline._synthesize("", "en", [])

        if not wav_bytes or len(wav_bytes) > MAX_AUDIO_BYTES:
            raise RuntimeError("ANSWER_AUDIO_INVALID")

        connection.send_bytes(b"\x01" + wav_bytes)

    except BaseException:
        # Do not send private text, model paths, or exception details.
        try:
            connection.send_bytes(b"\x00")
        except (OSError, EOFError):
            pass
    finally:
        connection.close()


def _piper_server(connection, model_directory):
    """Long-lived Piper process: voices load once, then answer in < 1 s."""
    try:
        from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline

        pipeline = LocalAnswerPipeline.__new__(LocalAnswerPipeline)
        pipeline.model_directory = Path(model_directory)
        pipeline._voices = {}
        for language in ("en", "fr"):
            try:
                pipeline._load_voice(language)
            except Exception:
                pass                      # reported when that voice is needed
        connection.send_bytes(b"R")
        while True:
            try:
                segments = connection.recv()
            except (EOFError, OSError):
                return
            try:
                pipeline._speech_segments = lambda *args, s=segments: s
                wav_bytes = pipeline._synthesize("", "en", [])
                if not wav_bytes or len(wav_bytes) > MAX_AUDIO_BYTES:
                    raise RuntimeError("ANSWER_AUDIO_INVALID")
                connection.send_bytes(b"\x01" + wav_bytes)
            except Exception:
                connection.send_bytes(b"\x00")
    except BaseException:
        return


class _PersistentPiper:
    """One resident Piper child per API process; replaced if it fails."""

    def __init__(self):
        self._lock = None
        self._process = None
        self._connection = None
        self._directory = None

    def _stop(self):
        process, connection = self._process, self._connection
        self._process = self._connection = None
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass
        if process is not None:
            if process.is_alive():
                process.kill()
            process.join(timeout=2)

    async def _ensure(self, model_directory, timeout):
        directory = str(model_directory)
        if (self._process is not None and self._process.is_alive()
                and self._directory == directory):
            return
        self._stop()
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        process = context.Process(target=_piper_server, args=(child, directory), daemon=True)
        process.start()
        child.close()
        self._process, self._connection, self._directory = process, parent, directory
        deadline = time.monotonic() + timeout
        while not parent.poll():
            if not process.is_alive() or time.monotonic() >= deadline:
                self._stop()
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")
            await asyncio.sleep(0.05)
        if parent.recv_bytes(16) != b"R":
            self._stop()
            raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")

    async def warm_up(self, model_directory, timeout=120):
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            await self._ensure(model_directory, timeout)

    async def synthesize(self, model_directory, segments, timeout_seconds):
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            deadline = time.monotonic() + timeout_seconds
            await self._ensure(model_directory, timeout_seconds)
            connection = self._connection
            try:
                connection.send(list(segments))
            except (OSError, ValueError):
                self._stop()
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE") from None
            while not connection.poll():
                if not self._process.is_alive() or time.monotonic() >= deadline:
                    self._stop()
                    raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")
                await asyncio.sleep(0.02)
            try:
                result = connection.recv_bytes(MAX_AUDIO_BYTES + 1)
            except (OSError, EOFError):
                self._stop()
                raise RuntimeError("ANSWER_AUDIO_INVALID") from None
            if result[:1] != b"\x01":
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")
            audio = result[1:]
            if not audio or len(audio) > MAX_AUDIO_BYTES:
                raise RuntimeError("ANSWER_AUDIO_INVALID")
            return audio


_PIPER = _PersistentPiper()


async def warm_up_tts(model_directory):
    """Start the resident Piper process (called at API start-up)."""
    await _PIPER.warm_up(model_directory)


async def synthesize_isolated(
    model_directory,
    segments,
    *,
    timeout_seconds=180,
    _worker=None,
):
    """Execute TTS in a terminable child process.

    Production uses one resident Piper process (voices loaded once). A
    custom ``_worker`` runs the original one-shot child for each request.
    """

    if timeout_seconds <= 0:
        raise ValueError("Invalid TTS timeout")

    if not segments:
        raise RuntimeError("ANSWER_AUDIO_INVALID")

    if _worker is None:
        return await _PIPER.synthesize(model_directory, segments, timeout_seconds)

    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)

    process = context.Process(
        target=_worker or _piper_worker,
        args=(sender, str(model_directory), segments),
        daemon=True,
    )

    started = False

    try:
        process.start()
        started = True
        sender.close()

        deadline = time.monotonic() + timeout_seconds

        while True:
            if receiver.poll():
                try:
                    result = receiver.recv_bytes(MAX_AUDIO_BYTES + 1)
                except (OSError, EOFError):
                    raise RuntimeError("ANSWER_AUDIO_INVALID") from None

                if result[:1] != b"\x01":
                    raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")

                audio = result[1:]

                if not audio or len(audio) > MAX_AUDIO_BYTES:
                    raise RuntimeError("ANSWER_AUDIO_INVALID")

                return audio

            if not process.is_alive():
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")

            if time.monotonic() >= deadline:
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")

            await asyncio.sleep(0.05)

    finally:
        receiver.close()
        sender.close()

        if started:
            if process.is_alive():
                process.terminate()

            process.join(timeout=2)

            if process.is_alive():
                process.kill()
                process.join(timeout=2)

            if process.is_alive():
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")

            process.close()
