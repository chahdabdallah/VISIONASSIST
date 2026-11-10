"""Persisted queue coordination for one sequential speech worker."""

import uuid
import time
import logging

from sqlalchemy import or_, select

from backend.app.models.identity import Session
from backend.app.models.questions import Question
from backend.app.services.question_jobs import (
    QuestionJobError,
    leased_question,
    renew_question_lease,
)
from backend.app.services.question_recovery import reconcile_question
from backend.app.speech.engine import SpeechError
from backend.app.speech.jobs import (
    prepare_speech_job, finish_speech_job, fail_speech_job,
)
from database.base import utc_now

logger = logging.getLogger(__name__)


class SpeechQueue:
    def __init__(self, session_factory, process, store):
        self.session_factory = session_factory
        self.process = process
        self.store = store
        self.worker_id = uuid.uuid4()
        self._last_lease_renewal = {}

    def authorized(self, job):
        with self.session_factory() as db:
            try:
                question = leased_question(
                    db, job.question_id, job.worker_id,
                )
                allowed = (
                    question.status == "transcribing"
                    and question.input_deleted_at is None
                    and question.input_audio_key == job.audio_key
                    and question.input_sha256 == job.audio_sha256
                )
                now = time.monotonic()
                previous = self._last_lease_renewal.get(job.question_id, 0)
                if allowed and now - previous >= 20:
                    renew_question_lease(
                        db, job.question_id, job.worker_id,
                        lease_seconds=120,
                    )
                    self._last_lease_renewal[job.question_id] = now
                db.commit()
                return allowed
            except QuestionJobError:
                db.rollback()
                return False

    def run_once(self):
        with self.session_factory() as db:
            now = utc_now()
            candidates = list(db.scalars(
                select(Question.id)
                .join(Session, Session.id == Question.session_id)
                .where(
                    Question.status == "queued",
                    Question.available_at <= now,
                    Question.deadline_at > now,
                    Question.input_expires_at > now,
                    Question.input_deleted_at.is_(None),
                    Question.input_audio_key.is_not(None),
                    Session.status == "active",
                    Session.stop_requested_at.is_(None),
                )
                .order_by(Question.available_at, Question.id)
                .limit(20)
            ))
            db.commit()

        job = None
        for question_id in candidates:
            with self.session_factory() as db:
                job = prepare_speech_job(db, question_id, self.worker_id)
                db.commit()
            if job is not None:
                break

        if job is None:
            return False

        started = time.monotonic()
        logger.info("Question %s speech transcription started.", job.question_id)
        try:
            transcript = self.process.transcribe_job(
                job,
                self.store,
                still_authorized=lambda: self.authorized(job),
            )
            with self.session_factory() as db:
                finish_speech_job(db, job, transcript)
                db.commit()
            logger.info(
                "Question %s speech transcription completed in %.1f seconds; retrieval handoff is queued.",
                job.question_id, time.monotonic() - started,
            )
        except QuestionJobError:
            with self.session_factory() as db:
                reconcile_question(db, job.question_id)
                db.commit()
        except SpeechError as error:
            logger.warning(
                "Question %s speech transcription failed: %s after %.1f seconds.",
                job.question_id, error.code, time.monotonic() - started,
            )
            with self.session_factory() as db:
                fail_speech_job(db, job, error.code)
                db.commit()
        except Exception:
            # Database failures propagate for restart/reconciliation.
            # They must not be disguised as successful processing.
            raise
        finally:
            self._last_lease_renewal.pop(job.question_id, None)

        return True


    def reconcile_pending(self):
        """Reconcile a bounded batch of expired or stopped work."""
        with self.session_factory() as db:
            now = utc_now()
            ids = list(db.scalars(
                select(Question.id)
                .join(Session, Session.id == Question.session_id)
                .where(
                    Question.status.notin_(["completed", "failed", "canceled"]),
                    or_(
                        Session.status != "active",
                        Session.stop_requested_at.is_not(None),
                        Question.deadline_at <= now,
                        Question.input_expires_at <= now,
                        Question.input_deleted_at.is_not(None),
                        Question.input_audio_key.is_(None),
                        (
                            (Question.status != "queued")
                            & (
                                Question.lease_owner.is_(None)
                                | Question.lease_expires_at.is_(None)
                                | (Question.lease_expires_at <= now)
                            )
                        ),
                    ),
                )
                .order_by(Question.state_changed_at, Question.id)
                .limit(20)
            ))
            db.commit()

        for question_id in ids:
            with self.session_factory() as db:
                reconcile_question(db, question_id)
                db.commit()
        return len(ids)
