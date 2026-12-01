"""Bounded scans for audio left unreferenced after interrupted writes."""

import os
import re
import time

from sqlalchemy import select, text

from backend.app.models.questions import Answer, Question


KEY_PATTERN = re.compile(r"[0-9a-f]{32}\.wav")


class OrphanAudioSweep:
    def __init__(self, factory, store, *, batch_size=20):
        self.factory = factory
        self.store = store
        self.batch_size = batch_size
        self.entries = None

    def close(self):
        if self.entries is not None:
            self.entries.close()
            self.entries = None

    def __call__(self):
        if self.entries is None:
            self.entries = os.scandir(self.store.root)

        # Longer than maximum configured retention plus upload grace.
        cutoff = time.time() - 3960

        for _ in range(self.batch_size):
            try:
                entry = next(self.entries)
            except StopIteration:
                self.close()
                break

            if (
                KEY_PATTERN.fullmatch(entry.name) is None
                or not entry.is_file(follow_symlinks=False)
            ):
                continue

            try:
                if entry.stat(follow_symlinks=False).st_mtime > cutoff:
                    continue
            except FileNotFoundError:
                continue

            with self.factory() as db:
                db.execute(text("SET LOCAL statement_timeout = '5s'"))
                input_reference = db.scalar(
                    select(Question.id).where(
                        Question.input_audio_key == entry.name,
                        Question.input_deleted_at.is_(None),
                    ).limit(1)
                )
                answer_reference = db.scalar(
                    select(Answer.id).where(
                        Answer.audio_key == entry.name,
                        Answer.audio_deleted_at.is_(None),
                    ).limit(1)
                )

            if input_reference is None and answer_reference is None:
                self.store.delete(entry.name)
