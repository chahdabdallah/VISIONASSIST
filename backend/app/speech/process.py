"""One reusable STT child process, with bounded parent-side waiting."""

import hashlib
import multiprocessing
import threading
import time

from backend.app.services.audio_validation import AudioValidationError
from backend.app.speech.engine import SpeechEngine, SpeechError, Transcript


def serve(connection, config):
    engine = SpeechEngine(config)
    try:
        while True:
            message = connection.recv()
            if message is None:
                return
            data, language = message
            try:
                result = engine.transcribe(data, language)
                connection.send(("ok", result))
            except AudioValidationError:
                connection.send(("error", "STT_INVALID_AUDIO"))
            except SpeechError as error:
                connection.send(("error", error.code))
            except Exception:
                connection.send(("error", "STT_INFERENCE_FAILED"))
    except (EOFError, BrokenPipeError, OSError):
        return
    finally:
        connection.close()


class SpeechProcess:
    def __init__(self, config, *, timeout_seconds=600):
        if not 1 <= timeout_seconds <= 600:
            raise ValueError("Invalid speech timeout.")
        self.config = config
        self.timeout_seconds = timeout_seconds
        self._process = None
        self._connection = None
        self._lock = threading.Lock()

    def _start(self):
        if self._process is not None and self._process.is_alive():
            return
        self._discard()
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        process = context.Process(
            target=serve, args=(child, self.config), daemon=True,
        )
        try:
            process.start()
        except Exception:
            parent.close()
            child.close()
            raise
        child.close()
        self._connection = parent
        self._process = process

    def _discard(self):
        process = self._process
        connection = self._connection
        self._process = None
        self._connection = None
        if connection is not None:
            connection.close()
        if process is not None:
            if process.is_alive():
                process.terminate()
            process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            if process.is_alive():
                # Do not permit a replacement while the old child survives.
                self._process = process
                raise SpeechError("STT_PROCESS_STOP_FAILED")
            process.close()

    def transcribe_job(self, job, store, *, still_authorized):
        if not self._lock.acquire(blocking=False):
            raise SpeechError("STT_BUSY")
        try:
            if not still_authorized():
                raise SpeechError("STT_CANCELED")
            try:
                data = store.read_bounded(
                    job.audio_key, max_bytes=1024 * 1024,
                )
            except Exception:
                raise SpeechError("STT_INPUT_UNAVAILABLE") from None

            if hashlib.sha256(data).hexdigest() != job.audio_sha256:
                raise SpeechError("STT_INVALID_AUDIO")

            deadline = time.monotonic() + self.timeout_seconds
            try:
                self._start()
                self._connection.send((data, job.language))
                next_check = 0.0
                while True:
                    now = time.monotonic()
                    if now >= deadline:
                        raise SpeechError("STT_TIMEOUT")
                    if now >= next_check:
                        if not still_authorized():
                            raise SpeechError("STT_CANCELED")
                        next_check = now + 1
                    if self._connection.poll(min(0.2, deadline - now)):
                        status, payload = self._connection.recv()
                        if time.monotonic() >= deadline:
                            raise SpeechError("STT_TIMEOUT")
                        if not still_authorized():
                            raise SpeechError("STT_CANCELED")
                        if status == "error":
                            raise SpeechError(payload)
                        if status != "ok" or not isinstance(payload, Transcript):
                            raise SpeechError("STT_INVALID_RESULT")
                        return payload
                    if not self._process.is_alive():
                        raise SpeechError("STT_INFERENCE_FAILED")
            except BaseException:
                self._discard()
                raise
        except SpeechError:
            raise
        except Exception:
            raise SpeechError("STT_INFERENCE_FAILED") from None
        finally:
            self._lock.release()

    def close(self):
        with self._lock:
            self._discard()
