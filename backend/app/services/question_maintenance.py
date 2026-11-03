"""Periodic reconciliation and private-media cleanup."""

import asyncio
import logging
from contextlib import asynccontextmanager

from sqlalchemy import select, text

from backend.app.models.questions import Question
from backend.app.services.question_cleanup import cleanup_question_audio


logger = logging.getLogger(__name__)


class QuestionMaintenanceBatch:
    def __init__(self, factory, store, *, batch_size=4):
        if not 1 <= batch_size <= 20:
            raise ValueError("Invalid maintenance batch size.")
        self.factory = factory
        self.store = store
        self.batch_size = batch_size
        self.cursor = None
        from backend.app.services.audio_orphans import OrphanAudioSweep
        self.orphans = OrphanAudioSweep(factory, store)

    def close(self):
        self.orphans.close()

    def __call__(self):
        self._maintain_questions()
        self.orphans()

    @staticmethod
    def bound_transaction(db):
        db.execute(text("SET LOCAL lock_timeout = '1s'"))
        db.execute(text("SET LOCAL statement_timeout = '5s'"))

    def _maintain_questions(self):
        with self.factory() as db:
            self.bound_transaction(db)
            query = select(Question.id).order_by(Question.id)
            if self.cursor is not None:
                query = query.where(Question.id > self.cursor)
            ids = list(db.scalars(query.limit(self.batch_size)))
            db.rollback()

        if not ids:
            self.cursor = None
            return

        for question_id in ids:
            try:
                with self.factory() as db:
                    self.bound_transaction(db)
                    cleanup_question_audio(db, question_id, self.store)
                    db.commit()
            except Exception:
                # Never log database parameters, file paths or private audio.
                logger.warning("Question maintenance will retry an item.")
            self.cursor = question_id


@asynccontextmanager
async def question_maintenance(app):
    from sqlalchemy.orm import sessionmaker

    from backend.app.core.config import get_settings
    from backend.app.services.audio_storage import (
        PrivateAudioStore, default_audio_root,
    )
    from database.session import get_engine

    settings = get_settings()
    app.state.question_maintenance_task = None
    if not settings.question_maintenance_enabled:
        yield
        return

    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    batch = QuestionMaintenanceBatch(
        factory, PrivateAudioStore(default_audio_root()),
    )
    stop = asyncio.Event()

    async def run():
        while not stop.is_set():
            try:
                await asyncio.to_thread(batch)
            except Exception:
                logger.warning("Question maintenance batch will retry.")
            try:
                await asyncio.wait_for(stop.wait(), timeout=5)
            except TimeoutError:
                pass

    task = asyncio.create_task(run())
    app.state.question_maintenance_task = task
    try:
        yield
    finally:
        stop.set()
        # Let the current bounded database operations finish before shutdown.
        try:
            await task
        finally:
            close = getattr(batch, "close", None)
            if close is not None:
                close()
            app.state.question_maintenance_task = None
