"""Short database transactions around private speech processing."""

from dataclasses import dataclass, field
import uuid

from backend.app.services.question_jobs import (
    QuestionJobError, advance_question, claim_question, leased_question,
)
from backend.app.services.question_recovery import reconcile_question
from backend.app.speech.engine import Transcript
from database.base import utc_now


@dataclass(frozen=True)
class SpeechJob:
    question_id: uuid.UUID
    worker_id: uuid.UUID
    language: str
    audio_key: str = field(repr=False)
    audio_sha256: str = field(repr=False)


SAFE_FAILURES = {
    "STT_UNSUPPORTED_LANGUAGE": "Please ask your question in English or French.",
    "STT_MODEL_UNAVAILABLE": "Speech recognition is temporarily unavailable.",
    "STT_MODEL_CHECKSUM_MISMATCH": "Speech recognition is temporarily unavailable.",
    "STT_INFERENCE_FAILED": "Speech recognition could not finish.",
    "STT_INVALID_RESULT": "Speech recognition returned an invalid result.",
    "STT_NO_SPEECH": "No speech was recognized. Please record again.",
    "STT_TIMEOUT": "Speech recognition could not finish within the processing window.",
    "STT_INPUT_UNAVAILABLE": "The question recording is unavailable.",
    "STT_INVALID_AUDIO": "The question recording could not be processed.",
}


def prepare_speech_job(db, question_id, worker_id):
    question = claim_question(
        db, question_id, worker_id, lease_seconds=120,
    )
    if question is None:
        return None
    return SpeechJob(
        question_id=question.id,
        worker_id=worker_id,
        language=(question.transcription_metadata or {}).get(
            "requested_language", question.language,
        ),
        audio_key=question.input_audio_key,
        audio_sha256=question.input_sha256,
    )


def finish_speech_job(db, job, transcript):
    if (
        not isinstance(transcript, Transcript)
        or transcript.language not in {"en", "fr"}
        or (job.language != "auto" and transcript.language != job.language)
        or not transcript.text.strip()
        or len(transcript.text) > 8000
    ):
        raise QuestionJobError("Invalid speech result.")

    question = leased_question(db, job.question_id, job.worker_id)
    if (
        question.status != "transcribing"
        or (
            job.language != "auto"
            and question.language != job.language
        )
        or question.input_audio_key != job.audio_key
        or question.input_sha256 != job.audio_sha256
        or question.input_deleted_at is not None
    ):
        raise QuestionJobError("Speech input is no longer available.")

    question.language = transcript.language
    question.transcript = transcript.text
    question.transcription_metadata = {
        "requested_language": job.language,
        "engine": "faster-whisper",
        "model_revision": transcript.model_revision,
        "compute_type": transcript.compute_type,
        "language": transcript.language,
        "elapsed_seconds": transcript.elapsed_seconds,
        "segment_count": transcript.segment_count,
        "mean_log_probability": transcript.mean_log_probability,
        "mean_no_speech_probability": transcript.mean_no_speech_probability,
    }
    question.last_error_code = None
    question.last_error_message = None
    question = advance_question(
        db, job.question_id, job.worker_id, "retrieving",
    )
    question.retrieval_metadata = {"handoff": "pending"}
    question.lease_owner = None
    question.lease_expires_at = None
    db.flush()
    return question


def fail_speech_job(db, job, code):
    if code not in SAFE_FAILURES:
        code = "STT_INFERENCE_FAILED"

    question = reconcile_question(db, job.question_id)
    if (
        question is None
        or question.status != "transcribing"
        or question.lease_owner != job.worker_id
    ):
        return False

    question = leased_question(db, job.question_id, job.worker_id)
    question.status = "failed"
    question.state_changed_at = utc_now()
    question.last_error_code = code
    question.last_error_message = SAFE_FAILURES[code]
    question.lease_owner = None
    question.lease_expires_at = None
    db.flush()
    return True
