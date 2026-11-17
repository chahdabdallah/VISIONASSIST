"""Issue 13: abandoned sessions are closed; sessions in use are never touched."""

import uuid
from datetime import timedelta

from backend.app.models.identity import Session, room_name_for_session
from backend.app.models.questions import Question
from backend.app.services.stale_sessions import (
    finalize_abandoned_sessions, idle_hours_setting,
)
from database.base import utc_now
from vision.storage.orm_models import VisualFrame

from test_auth_api import auth_client  # noqa: F401
from test_question_upload_api import upload_setup, USER_ID, SESSION_ID  # noqa: F401


def add_session(db, *, age_hours, status="active", stop_requested=False):
    sid = uuid.uuid4()
    when = utc_now() - timedelta(hours=age_hours)
    db.add(Session(
        id=sid, user_id=USER_ID, room_name=room_name_for_session(sid),
        status=status, created_at=when, updated_at=when,
        stop_requested_at=when if stop_requested else None,
    ))
    db.flush()
    return sid


def add_frame(db, sid, age_hours):
    when = utc_now() - timedelta(hours=age_hours)
    db.add(VisualFrame(
        frame_id=uuid.uuid4(), session_id=sid, captured_at=when,
        received_at=when, image_path="x.jpg", width=10, height=10,
        processing_status="completed",
    ))
    db.flush()


def statuses(db, *ids):
    db.expire_all()
    return [db.get(Session, sid).status for sid in ids]


def test_only_long_abandoned_sessions_are_closed(upload_setup):
    client, db, store = upload_setup
    abandoned = add_session(db, age_hours=30)
    abandoned_created = add_session(db, age_hours=30, status="created")
    recent = add_session(db, age_hours=1)
    old_but_streaming = add_session(db, age_hours=30)
    add_frame(db, old_but_streaming, age_hours=0.1)
    old_frames_only = add_session(db, age_hours=30)
    add_frame(db, old_frames_only, age_hours=20)
    already_stopping = add_session(db, age_hours=30, status="stopping",
                                   stop_requested=True)
    db.commit()

    closed = finalize_abandoned_sessions(db, idle_hours=6)

    assert closed == 3
    assert statuses(db, abandoned, abandoned_created, old_frames_only) == [
        "stopped", "stopped", "stopped"]
    assert statuses(db, recent, old_but_streaming, already_stopping) == [
        "active", "active", "stopping"]
    # The session the fixture is using right now is untouched.
    assert statuses(db, SESSION_ID) == ["active"]
    # Nothing is deleted: the old frames are still there.
    assert db.query(VisualFrame).filter_by(session_id=old_frames_only).count() == 1
    assert db.get(Session, abandoned).stop_requested_at is not None


def test_a_recent_question_keeps_the_session_open(upload_setup):
    client, db, store = upload_setup
    sid = add_session(db, age_hours=30)
    db.commit()
    from test_question_upload_api import upload
    # A question in the last hours counts as use.
    response = upload(client, session_id=sid)
    assert response.status_code == 202, response.text
    assert db.query(Question).filter_by(session_id=sid).count() == 1

    assert finalize_abandoned_sessions(db, idle_hours=6) == 0
    assert statuses(db, sid) == ["active"]


def test_cleanup_can_be_turned_off(upload_setup, monkeypatch):
    client, db, store = upload_setup
    sid = add_session(db, age_hours=30)
    db.commit()
    assert finalize_abandoned_sessions(db, idle_hours=0) == 0
    assert statuses(db, sid) == ["active"]
    monkeypatch.setenv("VISIONASSIST_ABANDONED_SESSION_HOURS", "0")
    assert idle_hours_setting() == 0
    monkeypatch.setenv("VISIONASSIST_ABANDONED_SESSION_HOURS", "bad")
    assert idle_hours_setting() == 6
    monkeypatch.delenv("VISIONASSIST_ABANDONED_SESSION_HOURS")
    assert idle_hours_setting() == 6


def test_startup_cleanup_never_raises(monkeypatch):
    import database.session as database_session
    from backend.app.services import stale_sessions

    def broken_engine():
        raise RuntimeError("database down")

    monkeypatch.setattr(database_session, "get_engine", broken_engine)
    assert stale_sessions.close_abandoned_sessions_at_startup() == 0
