"""Opt-in synthetic multimedia database demo for VISIONASSIST Task 19."""

import argparse
import os
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session as DbSession

from backend.app.models.identity import User, Session
from vision.storage.orm_models import VisualFrame, FrameOCR, FrameObject

USER_ID = UUID("19000000-0000-4000-8000-000000000001")
SESSION_IDS = [
    UUID("19000000-0000-4000-8000-000000000002"),
    UUID("19000000-0000-4000-8000-000000000003"),
]
FRAME_IDS = [
    UUID("19000000-0000-4000-8000-000000000004"),
    UUID("19000000-0000-4000-8000-000000000005"),
]
OCR_ID = UUID("19000000-0000-4000-8000-000000000006")
OBJECT_ID = UUID("19000000-0000-4000-8000-000000000007")


def database_engine():
    url = os.getenv("TEST_DATABASE_URL", "")
    if not url:
        raise RuntimeError("TEST_DATABASE_URL is required")

    parsed = make_url(url)
    if (
        parsed.drivername != "postgresql+psycopg"
        or parsed.database != "visionassist_test"
    ):
        raise RuntimeError(
            "This utility only supports the visionassist_test PostgreSQL database"
        )

    return create_engine(url, hide_parameters=True)


def seed(db):
    if db.get(User, USER_ID) is not None:
        raise RuntimeError("Seed user already exists. Run verify or cleanup.")

    if any(db.get(Session, sid) is not None for sid in SESSION_IDS):
        raise RuntimeError("Seed session IDs already exist")

    if any(db.get(VisualFrame, fid) is not None for fid in FRAME_IDS):
        raise RuntimeError("Seed frame IDs already exist")

    db.add(
        User(
            id=USER_ID,
            email="task19-seed@example.invalid",
            password_hash="synthetic-seed-not-for-login",
        )
    )
    db.flush()

    for sid in SESSION_IDS:
        db.add(
            Session(
                id=sid,
                user_id=USER_ID,
                status="active",
                room_name=f"visionassist_{sid}",
            )
        )

    db.flush()

    for index, (sid, fid) in enumerate(zip(SESSION_IDS, FRAME_IDS)):
        captured_at = datetime(
            2026, 10, 28, 10, index, tzinfo=timezone.utc
        )

        db.add(
            VisualFrame(
                frame_id=fid,
                session_id=sid,
                captured_at=captured_at,
                received_at=captured_at,
                image_path=f"synthetic-demo/{fid}.jpg",
                width=640,
                height=480,
                processing_status="completed",
            )
        )

    db.flush()

    db.add(
        FrameOCR(
            ocr_id=OCR_ID,
            frame_id=FRAME_IDS[0],
            text="EXIT",
            normalized_text="exit",
            language="en",
            confidence=0.95,
            bounding_box=[10, 20, 110, 60],
        )
    )

    db.add(
        FrameObject(
            detection_id=OBJECT_ID,
            frame_id=FRAME_IDS[1],
            label="chair",
            confidence=0.92,
            bounding_box=[100, 100, 250, 350],
            model_name="synthetic-demo",
        )
    )

    db.commit()
    print("Seed created: 1 user, 2 sessions, 2 frames, 1 OCR, 1 object")


def verify(db):
    counts = {
        "users": int(db.get(User, USER_ID) is not None),
        "sessions": sum(db.get(Session, sid) is not None for sid in SESSION_IDS),
        "frames": sum(db.get(VisualFrame, fid) is not None for fid in FRAME_IDS),
        "ocr": int(db.get(FrameOCR, OCR_ID) is not None),
        "objects": int(db.get(FrameObject, OBJECT_ID) is not None),
    }

    for name, count in counts.items():
        print(f"{name}: {count}")

    expected = {
        "users": 1,
        "sessions": 2,
        "frames": 2,
        "ocr": 1,
        "objects": 1,
    }

    if counts != expected:
        raise RuntimeError("Seed verification failed")

    frames = db.scalars(
        select(VisualFrame).where(VisualFrame.frame_id.in_(FRAME_IDS))
    ).all()

    for frame in frames:
        print(
            f"frame={frame.frame_id} session={frame.session_id} "
            f"status={frame.processing_status}"
        )

    print("Seed verification PASSED")


def cleanup(db):
    user = db.get(User, USER_ID)
    if user is None:
        print("No seed user found; nothing to clean")
        return

    if user.email != "task19-seed@example.invalid":
        raise RuntimeError("User ID does not match expected seed identity")

    owned_sessions = set(
        db.scalars(
            select(Session.id).where(Session.user_id == USER_ID)
        ).all()
    )

    if owned_sessions != set(SESSION_IDS):
        raise RuntimeError("Seed user has unexpected sessions; refusing cleanup")

    for fid in FRAME_IDS:
        frame = db.get(VisualFrame, fid)
        if frame is not None and frame.session_id not in SESSION_IDS:
            raise RuntimeError("Frame belongs to an unexpected session")

    for model, item_id in ((FrameOCR, OCR_ID), (FrameObject, OBJECT_ID)):
        item = db.get(model, item_id)
        if item is not None and item.frame_id not in FRAME_IDS:
            raise RuntimeError("Annotation belongs to an unexpected frame")

    for fid in FRAME_IDS:
        frame = db.get(VisualFrame, fid)
        if frame is not None:
            db.delete(frame)

    db.flush()

    for sid in SESSION_IDS:
        session = db.get(Session, sid)
        if session is not None:
            db.delete(session)

    db.flush()
    db.delete(user)
    db.commit()

    print("Seed records removed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["seed", "verify", "cleanup"])
    args = parser.parse_args()

    engine = database_engine()

    try:
        with DbSession(engine) as db:
            if args.action == "seed":
                seed(db)
            elif args.action == "verify":
                verify(db)
            else:
                cleanup(db)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
