"""Faster local visual model: Ollama's own llama-server with a small image budget.

Ollama starts its llama-server with ``--image-min-tokens 1024``: every camera
frame costs ~1,050 image tokens, i.e. ~90 s on the demo laptop's CPU. The same
binary and the same qwen2.5vl weights (already downloaded by Ollama) can run
with ~256 image tokens, which is enough for "a painting of a girl in a white
dress sitting on a chair" and roughly three times faster.

Everything is optional: when the binary or weights are not found, or the
server fails, callers fall back to the normal Ollama API.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)


class VlmServerUnavailable(RuntimeError):
    pass


def _ollama_models_root() -> Path:
    configured = os.environ.get("OLLAMA_MODELS")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".ollama" / "models"


def locate_weights(model_name: str) -> Path | None:
    """Blob of an Ollama model (it contains both the LLM and the image encoder)."""
    name, _, tag = model_name.partition(":")
    tag = tag or "latest"
    repository = name if "/" in name else f"library/{name}"
    manifest = _ollama_models_root() / "manifests" / "registry.ollama.ai" / repository / tag
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for layer in data.get("layers", ()):
        if layer.get("mediaType") == "application/vnd.ollama.image.model":
            digest = str(layer.get("digest", "")).replace(":", "-")
            blob = _ollama_models_root() / "blobs" / digest
            return blob if blob.is_file() else None
    return None


def locate_server() -> Path | None:
    configured = os.environ.get("VLM_LLAMA_SERVER")
    candidates = [Path(configured)] if configured else []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Programs" / "Ollama" / "lib" / "ollama" / "llama-server.exe")
    program_files = os.environ.get("ProgramFiles")
    if program_files:
        candidates.append(Path(program_files) / "Ollama" / "lib" / "ollama" / "llama-server.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


class LlamaServerVLM:
    """One private llama-server process, started on demand."""

    STARTUP_TIMEOUT = 240.0

    def __init__(self, *, command=None, port=11535, image_max_tokens=256,
                 image_min_tokens=64, context=2048, log_path=None):
        self.port = port
        self.base_url = f"http://127.0.0.1:{port}"
        self._command = command
        self.image_max_tokens = image_max_tokens
        self.image_min_tokens = image_min_tokens
        self.context = context
        self.log_path = log_path
        self._process = None
        self._lock = threading.Lock()
        self._idle_timer = None
        self.disabled_reason = None

    # ------------------------------------------------------------ process
    def command(self, model_name):
        if self._command is not None:
            return list(self._command)
        server = locate_server()
        weights = locate_weights(model_name)
        if server is None or weights is None:
            raise VlmServerUnavailable(
                f"llama-server or {model_name} weights not found"
            )
        threads = str(max(2, min(8, (os.cpu_count() or 4) // 2)))
        return [
            str(server), "--model", str(weights), "--mmproj", str(weights),
            "--host", "127.0.0.1", "--port", str(self.port),
            "--no-webui", "--offline", "-c", str(self.context), "-np", "1",
            "--no-jinja", "--chat-template", "chatml",
            # Ollama itself passes --image-min-tokens 1024; a small minimum
            # lets the 448 px frame we send cost ~256 tokens instead.
            "--image-min-tokens", str(self.image_min_tokens),
            "--flash-attn", "auto", "-b", "512", "-ub", "512", "-t", threads,
        ]

    def _healthy(self):
        try:
            with urllib.request.urlopen(self.base_url + "/health", timeout=2) as response:
                return response.status == 200
        except Exception:
            return False

    def _start(self, model_name):
        if self._process is not None and self._process.poll() is None:
            return
        command = self.command(model_name)
        log = subprocess.DEVNULL
        if self.log_path is not None:
            try:
                log = open(self.log_path, "ab", buffering=0)
            except OSError:
                log = subprocess.DEVNULL
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        started = time.monotonic()
        try:
            self._process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=flags,
            )
        finally:
            if log is not subprocess.DEVNULL:
                log.close()
        deadline = started + self.STARTUP_TIMEOUT
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                code = self._process.returncode
                self._process = None
                raise VlmServerUnavailable(f"llama-server exited with code {code}")
            if self._healthy():
                logger.info("Fast visual model server ready in %.1f s.", time.monotonic() - started)
                return
            time.sleep(0.5)
        self.stop()
        raise VlmServerUnavailable("llama-server did not become ready in time")

    def stop(self):
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()

    def _schedule_idle_stop(self, seconds):
        if self._idle_timer is not None:
            self._idle_timer.cancel()
        if seconds is None:
            return
        timer = threading.Timer(seconds, self._idle_stop)
        timer.daemon = True
        self._idle_timer = timer
        timer.start()

    def _idle_stop(self):
        if self._lock.acquire(blocking=False):
            try:
                self.stop()
                logger.info("Fast visual model server stopped to free memory.")
            finally:
                self._lock.release()

    # ------------------------------------------------------------ request
    def generate(self, *, model_name, system, question, image_base64, schema,
                 max_tokens, timeout, keep_seconds=None):
        """Ollama-like reply: {"response": text, "done_reason": "stop"|"length"}."""
        if self.disabled_reason is not None:
            raise VlmServerUnavailable(self.disabled_reason)
        with self._lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
            try:
                self._start(model_name)
            except VlmServerUnavailable as exc:
                self.disabled_reason = str(exc)
                raise
            body = {
                "messages": [
                    # The fixed instructions come first so the server can
                    # reuse their cached tokens on the next question.
                    {"role": "system", "content": system},
                    {"role": "user", "content": [
                        {"type": "image_url",
                         "image_url": {"url": "data:image/jpeg;base64," + image_base64}},
                        {"type": "text", "text": question},
                    ]},
                ],
                "temperature": 0,
                "max_tokens": int(max_tokens),
                "cache_prompt": True,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "answer", "schema": schema},
                },
            }
            request = urllib.request.Request(
                self.base_url + "/v1/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    data = json.loads(response.read(512 * 1024))
            except Exception as exc:
                raise VlmServerUnavailable(f"request failed: {type(exc).__name__}") from None
            finally:
                self._schedule_idle_stop(keep_seconds)
        try:
            choice = data["choices"][0]
            text = choice["message"]["content"]
            finish = choice.get("finish_reason") or "stop"
        except (KeyError, IndexError, TypeError):
            raise VlmServerUnavailable("malformed reply") from None
        return {"response": text, "done_reason": "length" if finish == "length" else "stop"}


_ENGINE = None
_ENGINE_LOCK = threading.Lock()


def get_engine():
    """The shared fast engine, or None when disabled by configuration."""
    global _ENGINE
    if os.environ.get("VLM_ENGINE", "llama-server").strip().lower() not in {"llama-server", "auto"}:
        return None
    with _ENGINE_LOCK:
        if _ENGINE is None:
            log_path = None
            try:
                from backend.app.core.logging_setup import log_directory

                log_path = log_directory() / "llama-server.log"
            except Exception:
                pass
            _ENGINE = LlamaServerVLM(log_path=log_path)
            server = locate_server()
            weights = locate_weights(os.environ.get("QUESTION_VLM_MODEL", "qwen2.5vl:3b"))
            if server is None or weights is None:
                _ENGINE.disabled_reason = "llama-server or model weights not found"
                logger.info("Fast visual model not available (%s); using Ollama.",
                            _ENGINE.disabled_reason)
            else:
                logger.info("Fast visual model available: %s", server)
        return _ENGINE
