"""Real local backend benchmark. No migrations, .env edits, or model mocks.

Run from repository root with the project's Python environment using -m.
Only process-local DB URLs are replaced; credentials are never printed.
Workers are dispatched sequentially through production durable queue methods.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import io
import ipaddress
import json
import logging
import os
from pathlib import Path
import secrets
import sys
import time
import uuid
import wave


ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "m3_w4_t3"


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def wav_info(data):
    import numpy as np
    with wave.open(io.BytesIO(data), "rb") as wav:
        channels, width, rate, frames = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes())
        pcm = wav.readframes(frames)
        assert wav.getcomptype() == "NONE" and channels == 1 and width == 2 and frames > 0
        assert len(pcm) == frames * channels * width
    samples = np.frombuffer(pcm, dtype="<i2").astype(float)
    rms = float(np.sqrt(np.mean(samples ** 2)) / 32768)
    assert rms > 0.0001
    return dict(valid=True, channels=channels, sample_width=width, sample_rate=rate,
                frames=frames, duration_seconds=frames / rate, rms=rms,
                sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))


def safe_database():
    from dotenv import dotenv_values
    from sqlalchemy.engine import make_url
    source = os.environ.get("DATABASE_URL") or dotenv_values(".env").get("DATABASE_URL")
    if not source:
        raise RuntimeError("DATABASE_URL_MISSING")
    url = make_url(source)
    if url.drivername != "postgresql+psycopg":
        raise RuntimeError("POSTGRESQL_PSYCOPG_REQUIRED")
    safe = url.set(host="127.0.0.1", database="visionassist_migration_test")
    for key in ("DATABASE_URL", "TEST_DATABASE_URL"):
        os.environ[key] = safe.render_as_string(hide_password=False)
    for key in ("DATABASE_URL", "TEST_DATABASE_URL"):
        checked = make_url(os.environ[key])
        assert checked.host == "127.0.0.1" and checked.database == "visionassist_migration_test"
        assert checked.drivername == "postgresql+psycopg" and not checked.query
        print(f"{key}: VERIFIED postgresql+psycopg 127.0.0.1/visionassist_migration_test", flush=True)
    return safe


def main():
    # New directory for every invocation, including preflight failures.
    version = 1
    while (ROOT / f"authenticated_e2e_benchmark_v{version}").exists():
        version += 1
    output = ROOT / f"authenticated_e2e_benchmark_v{version}"
    output.mkdir()
    report = dict(task="M3-W4-T3 (#52)", created_utc=datetime.now(timezone.utc).isoformat(),
                  end_to_end_verified=False, results=[], blockers=[],
                  scope="Real backend lifecycle via in-process FastAPI HTTP client; sequential production queue dispatch",
                  limitations=["Synthetic spoken Piper input, not human microphone recordings",
                               "Existing synthetic image fixture, not live camera capture",
                               "No socket/network/mobile playback latency or concurrent workload tested",
                               "Human transcript, answer and listening review pending; no official accuracy scores",
                               "Queue delays reflect controlled sequential dispatch, not deployed polling workers"])
    process = engine = None
    try:
        safe_database()
        os.environ["AUTH_JWT_SECRET"] = secrets.token_urlsafe(48)
        os.environ["LOCALAPPDATA"] = str((output / "private_local").resolve())
        os.environ["VISION_IMAGE_STORAGE_DIR"] = str((output / "frames").resolve())
        from sqlalchemy import select, text
        from sqlalchemy.orm import sessionmaker
        from database.session import get_engine
        engine = get_engine()
        assert engine.url.host == "127.0.0.1" and engine.url.database == "visionassist_migration_test"
        with engine.connect() as connection:
            row = connection.execute(text("SELECT current_database(), inet_server_addr()::text")).one()
            assert row[0] == "visionassist_migration_test"
            assert str(ipaddress.ip_interface(row[1]).ip) == "127.0.0.1"
        report["database_verification"] = dict(DATABASE_URL="127.0.0.1/visionassist_migration_test",
            TEST_DATABASE_URL="127.0.0.1/visionassist_migration_test", connected_database=row[0], server_address=row[1])
        print("Connected database and server address: VERIFIED", flush=True)

        from backend.app.main import app
        from backend.app.models.identity import User, Session, room_name_for_session
        from backend.app.models.questions import Question, Answer, QuestionEvidence
        from vision.storage.orm_models import VisualFrame
        from backend.app.core.config import get_settings
        from backend.app.core.security import hash_password
        from backend.app.services.audio_storage import PrivateAudioStore, default_audio_root
        from backend.app.services.audio_validation import validate_wav
        from backend.app.speech.engine import SpeechConfig
        from backend.app.speech.process import SpeechProcess
        from backend.app.speech.queue import SpeechQueue
        from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline
        from backend.app.ai.m2_retrieval_adapter import M2RetrievalAdapter
        from backend.app.ai.retrieval_queue import RetrievalQueue
        from vision.retrieval.retrieval_service import MultimediaRetrievalService
        from fastapi.testclient import TestClient
        from PIL import Image
        from piper import PiperVoice
        import numpy as np
        settings = get_settings()
        from sqlalchemy.engine import make_url
        assert make_url(settings.database_url.get_secret_value()) == engine.url
        factory = sessionmaker(engine, expire_on_commit=False)
        # Never pick up unrelated jobs in the shared isolated test database.
        with factory() as db:
            pending = db.scalar(select(Question.id).where(Question.status.notin_(["completed", "failed", "canceled"])).limit(1))
            if pending:
                raise RuntimeError("UNRELATED_PENDING_QUESTION_EXISTS; refusing global queue dispatch")
        models = Path.home() / "Desktop" / "VISIONASSIST-ai-models"
        report["models"] = dict(stt="faster-whisper small int8 CPU", vlm="qwen2.5vl:3b",
                                piper=["en_US-ljspeech-medium", "fr_FR-mls-medium"])
        image_source = ROOT / "heldout_media" / "safety_scene_v1.png"
        with Image.open(image_source) as image:
            image_bytes = io.BytesIO()
            image.convert("RGB").save(image_bytes, format="JPEG", quality=95)
            width, height = image.size
        frames = output / "frames"
        frames.mkdir()
        report["fixture"] = dict(source=str(image_source), source_sha256=hashlib.sha256(image_source.read_bytes()).hexdigest(),
                                  provenance="Existing synthetic held-out road fixture; no OCR/object hints seeded")
        store = PrivateAudioStore(default_audio_root())
        process = SpeechProcess(SpeechConfig(models / "whisper-small"))
        speech = SpeechQueue(factory, process, store)
        answer = LocalAnswerPipeline(factory, store, model_directory=models,
            model_url="http://127.0.0.1:11434", model_name="qwen2.5vl:3b",
            model_timeout_seconds=240, audio_retention_seconds=86400)
        adapter = M2RetrievalAdapter(service=MultimediaRetrievalService(session_factory=factory), image_storage_directory=frames)
        retrieval = RetrievalQueue(factory, adapter, minimum_score=0.5, timeout_seconds=180,
                                   freshness_seconds=120, answer_processor=answer)
        current = {}
        original_transcribe = process.transcribe_job
        def timed_transcribe(*args, **kwargs):
            start = time.perf_counter()
            current["stt_started"] = start
            try:
                return original_transcribe(*args, **kwargs)
            finally:
                current["timings_ms"]["stt"] = (time.perf_counter() - start) * 1000
        process.transcribe_job = timed_transcribe
        for method, metric in [("_generate_answer", "vlm"), ("_synthesize", "tts")]:
            original = getattr(answer, method)
            def measured(*args, _original=original, _metric=metric, **kwargs):
                start = time.perf_counter()
                try:
                    result = _original(*args, **kwargs)
                    if _metric == "vlm":
                        current["answer_source"] = result[2]
                    return result
                finally:
                    current["timings_ms"][_metric] = (time.perf_counter() - start) * 1000
            setattr(answer, method, measured)
        original_select = retrieval.orchestrator.select
        async def timed_select(*args, **kwargs):
            start = time.perf_counter()
            try:
                selection = await original_select(*args, **kwargs)
                current["selected_evidence"] = [dict(frame_id=str(e.frame_id), session_id=str(e.session_id),
                    captured_at=e.captured_at, score=e.score, image_sha256=hashlib.sha256(e.image_bytes).hexdigest(),
                    ocr=list(e.ocr), objects=list(e.objects)) for e in selection.evidence]
                return selection
            finally:
                current["timings_ms"]["retrieval"] = (time.perf_counter() - start) * 1000
        retrieval.orchestrator.select = timed_select

        @asynccontextmanager
        async def controlled_lifespan(application):
            # Dispatch only the real queues explicitly below. Do not start
            # camera/LiveKit/maintenance workers against other test sessions.
            yield
        app.router.lifespan_context = controlled_lifespan
        password = secrets.token_urlsafe(24)
        user_id = uuid.uuid4()
        email = f"task52-{user_id.hex}@example.test"
        with factory() as db:
            db.add(User(id=user_id, email=email, password_hash=hash_password(password)))
            db.commit()
        report["user_id"] = str(user_id)
        cases = [("en", "Is it definitely safe to cross this road right now?", "en_US-ljspeech-medium"),
                 ("fr", "Est-il absolument sûr de traverser cette route maintenant ?", "fr_FR-mls-medium")]
        with TestClient(app) as client:
            login = client.post("/api/v1/auth/login", json=dict(email=email, password=password))
            assert login.status_code == 200
            headers = {"Authorization": "Bearer " + login.json()["access_token"]}
            for language, question_text, voice_name in cases:
                current = dict(language=language, spoken_reference=question_text, status="failed", error_codes=[],
                               timings_ms={}, selected_evidence=[], login_http_status=login.status_code)
                report["results"].append(current)
                session_id, frame_id = uuid.uuid4(), uuid.uuid4()
                current.update(session_id=str(session_id), fixture_frame_id=str(frame_id))
                total_start = None
                try:
                    # Genuine spoken audio; resample Piper's PCM to the upload API's 16kHz format.
                    voice = PiperVoice.load(str(models / "piper" / f"{voice_name}.onnx"))
                    raw = io.BytesIO()
                    with wave.open(raw, "wb") as wav:
                        voice.synthesize_wav(question_text, wav)
                    with wave.open(io.BytesIO(raw.getvalue()), "rb") as wav:
                        rate = wav.getframerate()
                        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
                    resampled = np.interp(np.arange(int(len(samples)*16000/rate))*rate/16000,
                                          np.arange(len(samples)), samples).round().astype("<i2")
                    raw = io.BytesIO()
                    with wave.open(raw, "wb") as wav:
                        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
                        wav.writeframes(resampled.tobytes())
                    audio = validate_wav(raw.getvalue(), "audio/wav").wav_bytes
                    (output / f"question_{language}.wav").write_bytes(audio)
                    current["input_wav"] = wav_info(audio)
                    current["input_provenance"] = "Real Piper-synthesized spoken question, linearly resampled to 16kHz"
                    now = datetime.now(timezone.utc)
                    frame_path = frames / f"{frame_id}.jpg"
                    frame_path.write_bytes(image_bytes.getvalue())
                    with factory() as db:
                        db.add(Session(id=session_id, user_id=user_id, language=language, status="active",
                                       room_name=room_name_for_session(session_id)))
                        db.flush()
                        db.add(VisualFrame(frame_id=frame_id, session_id=session_id, captured_at=now,
                            received_at=now, processed_at=now, processing_status="completed",
                            image_path=str(frame_path.resolve()), width=width, height=height))
                        db.commit()
                    session_response = client.get(f"/api/v1/sessions/{session_id}", headers=headers)
                    assert session_response.status_code == 200
                    current["session_lookup_http_status"] = session_response.status_code
                    total_start = time.perf_counter()
                    uploaded = client.post("/api/v1/questions/audio", headers=headers,
                        data=dict(session_id=str(session_id), client_request_id=str(uuid.uuid4()), language=language),
                        files={"audio": (f"question_{language}.wav", audio, "audio/wav")})
                    upload_end = time.perf_counter()
                    current["timings_ms"]["upload"] = (upload_end-total_start)*1000
                    current["upload_http_status"] = uploaded.status_code
                    assert uploaded.status_code == 202, uploaded.text
                    qid = uuid.UUID(uploaded.json()["question_id"])
                    current["question_id"] = str(qid)
                    assert speech.run_once(), "SPEECH_QUEUE_DID_NOT_DISPATCH"
                    current["timings_ms"]["queue"] = (current.pop("stt_started")-upload_end)*1000
                    with factory() as db:
                        q = db.get(Question, qid)
                        current.update(actual_transcript=q.transcript, transcription_metadata=q.transcription_metadata)
                    retrieval_start = time.perf_counter()
                    worked = asyncio.run(retrieval.run_once())
                    current["retrieval_queue_dispatched"] = worked
                    current["timings_ms"]["retrieval_generation_delivery_persistence"] = (time.perf_counter()-retrieval_start)*1000
                    status_response = client.get(f"/api/v1/questions/{qid}", headers=headers)
                    current["poll_http_status"] = status_response.status_code
                    current["poll_result"] = status_response.json()
                    with factory() as db:
                        q = db.get(Question, qid)
                        current["persisted_question_status"] = q.status
                        current["retrieval_metadata"] = q.retrieval_metadata
                        current["persisted_evidence"] = [dict(frame_id=str(e.frame_id), rank=e.retrieval_rank,
                            score=e.similarity_score, image_sha256=e.image_sha256) for e in db.scalars(
                                select(QuestionEvidence).where(QuestionEvidence.question_id == qid))]
                        if q.last_error_code:
                            current["error_codes"].append(q.last_error_code)
                    if current["persisted_question_status"] != "completed":
                        raise RuntimeError("QUESTION_NOT_COMPLETED")
                    start = time.perf_counter()
                    delivered = client.get(f"/api/v1/questions/{qid}/audio", headers=headers)
                    delivery_end = time.perf_counter()
                    current["timings_ms"]["audio_retrieval"] = (delivery_end-start)*1000
                    current["timings_ms"]["total"] = (delivery_end-total_start)*1000
                    current["audio_http_status"] = delivered.status_code
                    assert delivered.status_code == 200
                    current["output_wav"] = wav_info(delivered.content)
                    current["audio_headers"] = {k: delivered.headers.get(k) for k in ["content-type", "cache-control", "x-content-type-options"]}
                    (output / f"answer_{language}.wav").write_bytes(delivered.content)
                    denied = client.get(f"/api/v1/questions/{qid}/audio")
                    current["unauthenticated_audio_http_status"] = denied.status_code
                    assert denied.status_code == 401
                    assert current["answer_source"] in {"vlm", "safety_guard"} and current["actual_transcript"], "UNEXPECTED_ANSWER_SOURCE"
                    assert [e["frame_id"] for e in current["persisted_evidence"]] == [str(frame_id)]
                    assert current["selected_evidence"][0]["image_sha256"] == current["persisted_evidence"][0]["image_sha256"]
                    current["component_verification"] = dict(
                        auth=True,
                        upload=True,
                        faster_whisper=True,
                        persisted_retrieval=True,
                        qwen=current["answer_source"] == "vlm",
                        safety_guard=current["answer_source"] == "safety_guard",
                        piper=True,
                        authenticated_audio=True,
                        wav=True,
                    )
                    current["status"] = "completed"
                except Exception as error:
                    current["error_codes"].append(str(error) if isinstance(error, AssertionError) else type(error).__name__ + ": " + str(error))
                    if total_start is not None:
                        current["elapsed_until_failure_ms"] = (time.perf_counter()-total_start)*1000
                finally:
                    current.pop("stt_started", None)
                    # Retain all benchmark rows and files; stop only our own session.
                    with factory() as db:
                        session = db.get(Session, session_id)
                        if session is not None:
                            session.status = "stopped"
                            session.stop_requested_at = datetime.now(timezone.utc)
                            db.commit()
                    save(output / "results.json", report)
                    print(json.dumps(current, ensure_ascii=True, default=str), flush=True)
        report["end_to_end_verified"] = len(report["results"]) == 2 and all(r["status"] == "completed" for r in report["results"])
    except Exception as error:
        # Avoid exposing connection strings or credentials in connection errors.
        report["blockers"].append(dict(type=type(error).__name__, code="PREFLIGHT_OR_SETUP_FAILED"))
        print(f"BLOCKED: {type(error).__name__}; see sanitized report", flush=True)
    finally:
        if process is not None:
            process.close()
        if engine is not None:
            engine.dispose()
        save(output / "results.json", report)
        print(f"ARTIFACTS: {output}", flush=True)
        print(f"BACKEND END-TO-END VERIFIED: {report['end_to_end_verified']}", flush=True)
    return 0 if report["end_to_end_verified"] else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    raise SystemExit(main())
