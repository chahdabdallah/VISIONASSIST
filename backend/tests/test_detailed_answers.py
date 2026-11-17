"""Descriptions ("a painting of a girl in a white dress...") via the visual model."""
import json
import sys
import textwrap
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline
from backend.app.ai.vlm_server import LlamaServerVLM, VlmServerUnavailable

NOW = datetime(2026, 11, 16, 15, tzinfo=timezone.utc)
SCHEMA = {"type": "object", "properties": {"evidence": {"type": "string"},
          "uncertainty": {"type": "string"}}, "required": ["evidence", "uncertainty"]}


def evidence(objects):
    return [SimpleNamespace(image_bytes=b"jpeg", captured_at=NOW, ocr=(), processing_status="completed",
                            objects=tuple({"label": l, "confidence": c} for l, c in objects))]


class FakeEngine:
    disabled_reason = None

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, []

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return {"response": json.dumps(self.reply), "done_reason": "stop"}


def pipeline(monkeypatch, engine):
    item = object.__new__(LocalAnswerPipeline)
    item.model_name, item.model_url, item.model_timeout_seconds = "qwen2.5vl:3b", "http://x", 30
    item.fast_engine = engine
    monkeypatch.setattr(item, "_compact_image", lambda data, size=336: b"small")

    def no_ollama(*args, **kwargs):
        raise OSError("Ollama not running")

    monkeypatch.setattr("backend.app.ai.local_answer_pipeline.urllib.request.urlopen", no_ollama)
    return item


PAINTING = {"evidence": "A painting of a girl in a white dress sitting on a wooden chair.",
            "uncertainty": "Her face is not clear."}


def test_what_is_this_on_a_painting_is_described(monkeypatch):
    engine = FakeEngine(PAINTING)
    answer, _, source = pipeline(monkeypatch, engine)._generate_answer(
        "What is this?", "en", evidence([("painting", 0.79), ("person", 0.61)]), NOW)
    assert source == "vlm" and "white dress" in answer
    assert "describe" in engine.calls[0]["system"]          # detail instructions


def test_describe_question_uses_the_visual_model_even_for_a_cup(monkeypatch):
    engine = FakeEngine({"evidence": "A white mug with a lid and a leaf print.", "uncertainty": "None."})
    answer, _, source = pipeline(monkeypatch, engine)._generate_answer(
        "Describe this cup", "en", evidence([("cup", 0.95)]), NOW)
    assert source == "vlm" and "leaf" in answer


def test_plain_object_question_stays_instant(monkeypatch):
    engine = FakeEngine(PAINTING)
    answer, _, source = pipeline(monkeypatch, engine)._generate_answer(
        "What is this?", "en", evidence([("cup", 0.95)]), NOW)
    assert source == "detector" and "cup" in answer and engine.calls == []


def test_visual_model_failure_falls_back_to_the_instant_answer(monkeypatch):
    engine = FakeEngine(error=VlmServerUnavailable("down"))
    answer, _, source = pipeline(monkeypatch, engine)._generate_answer(
        "Qu'est-ce que c'est ?", "fr", evidence([("painting", 0.79), ("person", 0.61)]), NOW)
    assert source == "detector" and "tableau" in answer


def fake_server_script(tmp_path, reply):
    script = tmp_path / "fake_llama_server.py"
    script.write_text(textwrap.dedent(f"""
        import json, sys
        from http.server import BaseHTTPRequestHandler, HTTPServer
        port = int(sys.argv[sys.argv.index("--port") + 1])
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                self.send_response(200 if self.path == "/health" else 404); self.end_headers()
                self.wfile.write(b"{{}}")
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
                assert body["response_format"]["type"] == "json_schema"
                out = {{"choices": [{{"message": {{"content": json.dumps({reply!r})}}, "finish_reason": "stop"}}]}}
                data = json.dumps(out).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()
                self.wfile.write(data)
        HTTPServer(("127.0.0.1", port), H).serve_forever()
    """), encoding="utf-8")
    return script


def test_llama_server_engine_starts_answers_and_stops(tmp_path):
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    script = fake_server_script(tmp_path, PAINTING)
    engine = LlamaServerVLM(command=[sys.executable, str(script), "--port", str(port)], port=port)
    try:
        reply = engine.generate(model_name="qwen2.5vl:3b", system="s", question="q",
                                image_base64="AAAA", schema=SCHEMA, max_tokens=50, timeout=20)
        assert json.loads(reply["response"]) == PAINTING and reply["done_reason"] == "stop"
        assert engine._process is not None and engine._process.poll() is None
    finally:
        engine.stop()
    assert engine._process is None


def test_missing_server_disables_the_engine_once(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.ai.vlm_server.locate_server", lambda: None)
    engine = LlamaServerVLM(port=1)
    for _ in range(2):
        with pytest.raises(VlmServerUnavailable):
            engine.generate(model_name="qwen2.5vl:3b", system="s", question="q",
                            image_base64="AAAA", schema=SCHEMA, max_tokens=5, timeout=5)
    assert engine.disabled_reason


def test_weights_are_found_from_the_ollama_manifest(tmp_path, monkeypatch):
    from backend.app.ai.vlm_server import locate_weights

    root = tmp_path / "models"
    manifest = root / "manifests" / "registry.ollama.ai" / "library" / "qwen2.5vl" / "3b"
    manifest.parent.mkdir(parents=True)
    blob = root / "blobs" / "sha256-abc"
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"gguf")
    manifest.write_text(json.dumps({"layers": [
        {"mediaType": "application/vnd.ollama.image.license", "digest": "sha256:zzz"},
        {"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:abc"},
    ]}), encoding="utf-8")
    monkeypatch.setenv("OLLAMA_MODELS", str(root))
    assert locate_weights("qwen2.5vl:3b") == blob


def test_french_prefers_the_clear_siwis_voice(tmp_path):
    item = object.__new__(LocalAnswerPipeline)
    from pathlib import Path
    item.model_directory = Path(tmp_path)
    (tmp_path / "piper").mkdir()
    (tmp_path / "piper" / "fr_FR-mls-medium.onnx").write_bytes(b"x")
    assert item._voice_path("fr")[0] == "fr_FR-mls-medium"
    (tmp_path / "piper" / "fr_FR-siwis-medium.onnx").write_bytes(b"x")
    assert item._voice_path("fr")[0] == "fr_FR-siwis-medium"
    assert item._voice_path("en") == (None, None)


def test_answer_waits_briefly_for_the_question_frame_analysis(monkeypatch):
    """The frame is still being analysed when the answer stage starts; its
    detections arrive ~1 s later and give the instant answer."""
    from contextlib import contextmanager
    from uuid import uuid4

    frame_id = uuid4()
    calls = {"n": 0}
    row = SimpleNamespace(frame_id=frame_id, processing_status="processing", processed_at=None)
    cup = SimpleNamespace(frame_id=frame_id, label="cup", confidence=0.6,
                          model_name="t", bounding_box=[0, 0, 1, 1])

    class FakeDb:
        def scalars(self, statement):
            table = statement.column_descriptions[0]["entity"].__name__
            if table == "VisualFrame":
                calls["n"] += 1
                if calls["n"] >= 3:
                    row.processing_status = "completed"
                return [row]
            return [cup] if table == "FrameObject" else []

    @contextmanager
    def factory():
        yield FakeDb()

    item = pipeline(monkeypatch, FakeEngine(PAINTING))
    item.session_factory = factory
    item.REFRESH_WAIT_SECONDS = 5
    monkeypatch.setattr("backend.app.ai.local_answer_pipeline.time.sleep", lambda s: None)
    pending = [SimpleNamespace(frame_id=frame_id, image_bytes=b"jpeg", captured_at=NOW, ocr=(),
                               objects=(), processing_status="processing", processed_at=None,
                               session_id=uuid4(), expires_at=NOW, score=0.9,
                               image_mime_type="image/jpeg", deleted=False)]
    from backend.app.ai.retrieval_contract import VisualEvidence
    evidence = (VisualEvidence(**vars(pending[0])),)
    answer, _, source = item._generate_answer("What object is that?", "en", evidence, NOW)
    assert source == "detector" and "cup" in answer and calls["n"] >= 3


def test_safe_answer_uses_verified_detections_and_text():
    from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline as L

    frame = SimpleNamespace(processing_status="completed",
                            objects=({"label": "cup", "confidence": 0.9},
                                     {"label": "toilet", "confidence": 0.3}),
                            ocr=({"text": "EXIT", "confidence": 0.95, "language": None,
                                  "bounding_box": [0, 0, 1, 1]},))
    answer, uncertain = L._safe_answer("en", [frame])
    assert uncertain is True
    assert "cup" in answer and "toilet" not in answer and "EXIT" in answer
    answer_fr, _ = L._safe_answer("fr", [frame])
    assert "tasse" in answer_fr and "Réessayez" in answer_fr
    nothing, _ = L._safe_answer("en", [])
    assert "could not get a clear answer" in nothing


def test_only_visual_model_failures_are_recovered():
    from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline as L

    item = object.__new__(L)
    question = {"language": "en"}
    selection = SimpleNamespace(evidence=[])
    job = SimpleNamespace(question_id="q")
    for code in ("ANSWER_MODEL_INVALID_RESULT", "ANSWER_MODEL_UNAVAILABLE"):
        text, uncertain, source = item._recover_answer(job, question, selection, code)
        assert source == "fallback" and uncertain is True and text
    with pytest.raises(RuntimeError, match="ANSWER_AUDIO_UNAVAILABLE"):
        item._recover_answer(job, question, selection, "ANSWER_AUDIO_UNAVAILABLE")
