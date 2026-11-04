"""Orphan scans use synthetic audio files in temporary private storage."""

import os
import time
import uuid

from backend.app.models.questions import Question
from backend.app.services.audio_orphans import OrphanAudioSweep

from test_question_upload_api import auth_client, upload_setup, upload
from test_question_maintenance import factory_for


def age_file(store, key):
    old = time.time() - 7200
    os.utime(store.root / key, (old, old))


def test_old_unreferenced_audio_is_deleted(upload_setup):
    client, db, store = upload_setup
    key = store.save(b"synthetic-orphan")
    age_file(store, key)
    sweep = OrphanAudioSweep(factory_for(db), store)
    try:
        sweep()
        assert not (store.root / key).exists()
    finally:
        sweep.close()


def test_recent_unreferenced_audio_is_preserved(upload_setup):
    client, db, store = upload_setup
    key = store.save(b"recent-upload")
    sweep = OrphanAudioSweep(factory_for(db), store)
    try:
        sweep()
        assert store.read(key) == b"recent-upload"
    finally:
        sweep.close()


def test_referenced_audio_is_preserved(upload_setup):
    client, db, store = upload_setup
    submitted = upload(client)
    assert submitted.status_code == 202
    question = db.get(
        Question, uuid.UUID(submitted.json()["question_id"]),
    )
    key = question.input_audio_key
    age_file(store, key)

    sweep = OrphanAudioSweep(factory_for(db), store)
    try:
        sweep()
        assert store.read(key).startswith(b"RIFF")
    finally:
        sweep.close()


def test_unrecognized_files_are_untouched(upload_setup):
    client, db, store = upload_setup
    path = store.root / "unrelated.txt"
    path.write_bytes(b"leave-this-file")
    old = time.time() - 7200
    os.utime(path, (old, old))

    sweep = OrphanAudioSweep(factory_for(db), store)
    try:
        sweep()
        assert path.read_bytes() == b"leave-this-file"
    finally:
        sweep.close()
