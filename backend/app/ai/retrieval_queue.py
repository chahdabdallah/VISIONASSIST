"""Persisted retrieval-stage coordination; no search algorithms."""

import asyncio
from dataclasses import dataclass
import logging
import time
import uuid

from sqlalchemy import select

from backend.app.ai.evidence_orchestrator import EvidenceOrchestrator
from backend.app.ai.evidence_persistence import persist_selection
from backend.app.ai.question_intent import interpret_question
from backend.app.ai.retrieval_jobs import claim_retrieval
from backend.app.ai.runtime_limits import StageError, StagePolicy
from backend.app.models.questions import Question
from backend.app.services.question_jobs import QuestionJobError
from backend.app.services.question_recovery import reconcile_question
from database.base import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetrievalJob:
    question_id: uuid.UUID
    session_id: uuid.UUID
    worker_id: uuid.UUID
    intent: object


class RetrievalQueue:
    def __init__(
        self, session_factory, adapter, *, minimum_score,
        timeout_seconds=180, freshness_seconds=120,
        answer_processor=None, stage_runner=None,
    ):
        self.session_factory = session_factory
        self.worker_id = uuid.uuid4()
        self.answer_processor = answer_processor
        self.stage_runner = stage_runner
        self.retrieval_policy = StagePolicy(timeout_seconds + 1)
        self.orchestrator = EvidenceOrchestrator(
            adapter,
            minimum_score=minimum_score,
            timeout_seconds=timeout_seconds,
            freshness_seconds=freshness_seconds,
        )

    def prepare(self):
        with self.session_factory() as db:
            ids = list(db.scalars(
                select(Question.id)
                .where(
                    Question.status == "retrieving",
                    Question.lease_owner.is_(None),
                    Question.deadline_at > utc_now(),
                )
                .order_by(Question.created_at, Question.id)
                .limit(20)
            ))
            db.commit()

        for question_id in ids:
            with self.session_factory() as db:
                question = claim_retrieval(db, question_id, self.worker_id)
                if question is None:
                    db.commit()
                    continue
                intent = interpret_question(
                    question.transcript,
                    question.language,
                    question.created_at,
                )
                job = RetrievalJob(
                    question.id, question.session_id, self.worker_id, intent,
                )
                db.commit()
                return job
        return None

    def reject_changed_result(self, job):
        with self.session_factory() as db:
            question = reconcile_question(db, job.question_id)
            if (
                question is not None
                and question.status == "retrieving"
                and question.lease_owner == job.worker_id
            ):
                question.status = "failed"
                question.state_changed_at = utc_now()
                question.last_error_code = "EVIDENCE_CHANGED"
                question.last_error_message = (
                    "Visual evidence changed or became unavailable."
                )
                question.lease_owner = None
                question.lease_expires_at = None
                metadata = dict(question.retrieval_metadata or {})
                metadata["outcome"] = "unavailable"
                question.retrieval_metadata = metadata
            db.commit()

    async def run_once(self):
        job = self.prepare()
        if job is None:
            return False
        retrieval_started = time.monotonic()
        logger.info(
            "Question %s entered visual evidence retrieval.", job.question_id,
        )
        heartbeat = None
        if self.answer_processor is not None:
            heartbeat = asyncio.create_task(
                self.answer_processor.renew_lease(job),
            )
        try:
            try:
                operation = lambda: self.orchestrator.select(
                    job.session_id, job.intent,
                )
                if self.stage_runner is None:
                    selection = await operation()
                else:
                    selection = await self.stage_runner.run(
                        "retrieval", operation, self.retrieval_policy,
                    )
            except StageError as error:
                # The claimed question must leave `retrieving` even when the
                # outer stage cap fires; otherwise it waits for lease recovery.
                from backend.app.ai.evidence_orchestrator import EvidenceSelection

                reason = (
                    "RETRIEVAL_TIMEOUT"
                    if error.code == "timeout"
                    else "RETRIEVAL_OVERLOADED"
                    if error.code == "overloaded"
                    else "RETRIEVAL_FAILED"
                )
                selection = EvidenceSelection("unavailable", reason=reason)
            logger.info(
                "Question %s evidence retrieval finished: outcome=%s items=%d elapsed_seconds=%.1f.",
                job.question_id,
                selection.status,
                len(selection.evidence),
                time.monotonic() - retrieval_started,
            )
            try:
                with self.session_factory() as db:
                    persist_selection(
                        db,
                        question_id=job.question_id,
                        worker_id=job.worker_id,
                        intent=job.intent,
                        selection=selection,
                    )
                    db.commit()
            except QuestionJobError:
                self.reject_changed_result(job)
                return True
            if selection.status == "selected" and self.answer_processor is not None:
                logger.info(
                    "Question %s entered answer generation.", job.question_id,
                )
                await self.answer_processor.process(job, selection)
        finally:
            if heartbeat is not None:
                heartbeat.cancel()
                try:
                    await heartbeat
                except asyncio.CancelledError:
                    pass
        return True
