"""Session-scoped multimedia persistence using Member 3's shared SQLAlchemy sessions.

Only trusted backend/worker callers may use this repository. Authorization is
performed by Member 3; every frame operation still requires its session UUID.
"""
from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass
from uuid import UUID, uuid4
from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
from sqlalchemy import and_, or_, select

from vision.interfaces import FrameRepository
from vision.storage.models import (
    FrameRecord,
    OCRResult,
    DetectionResult,
    SelectedFrame,
    validate_timestamp,
)

if TYPE_CHECKING:
    from vision.storage.image_store import ImageStore


class PersistenceError(RuntimeError):
    pass


@dataclass(frozen=True)
class ExpiredFrame:
    session_id: UUID
    frame_id: UUID
    created_at: datetime


def _orm():
    # Lazy import: streaming should not require Member 3's database package.
    # Load the FK target into the shared SQLAlchemy metadata before the frame
    # mapper is used in an isolated vision-worker process.
    from backend.app.models import identity as _identity_models  # noqa: F401
    from vision.storage.orm_models import (
        VisualFrame,
        FrameOCR,
        FrameObject,
        VisionProcessingEvent,
    )
    from backend.app.models.identity import Session
    return VisualFrame, FrameOCR, FrameObject, VisionProcessingEvent, Session


def _session_factory():
    from database.session import get_engine
    from sqlalchemy.orm import sessionmaker
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def _record(frame):
    captured_at = frame.captured_at

    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise ValueError("Database returned a timezone-naive timestamp")

    return FrameRecord(
        frame_id=frame.frame_id,
        session_id=frame.session_id,
        captured_at=captured_at.astimezone(timezone.utc),
        image_path=frame.image_path,
        width=frame.width,
        height=frame.height,
        processing_status=frame.processing_status,
    )


def _uuid(value, name):
    if not isinstance(value, UUID):
        raise TypeError(f"{name} must be UUID")


def _box(value):
    coords = list(value)

    if len(coords) != 4 or any(not np.isfinite(v) for v in coords):
        raise ValueError("Bounding box must be four finite coordinates")

    x1, y1, x2, y2 = coords

    if x1 < 0 or y1 < 0 or x2 <= x1 or y2 <= y1:
        raise ValueError("Invalid bounding box")

    return [float(v) for v in coords]


class PostgreSQLFrameRepository(FrameRepository):
    def __init__(self, image_store: ImageStore | None = None, session_factory=None):
        self.image_store = image_store
        self.session_factory = session_factory or _session_factory()

    def save(self, frame: FrameRecord) -> None:
        """Persist existing metadata; caller guarantees the image is stored."""
        VisualFrame, *_ = _orm()

        with self.session_factory() as db:
            try:
                existing = db.get(VisualFrame, frame.frame_id)

                if existing is not None:
                    if (
                        existing.session_id == frame.session_id
                        and existing.image_path == frame.image_path
                    ):
                        return

                    raise ValueError("frame_id collision")

                db.add(
                    VisualFrame(
                        frame_id=frame.frame_id,
                        session_id=frame.session_id,
                        captured_at=frame.captured_at,
                        received_at=frame.captured_at,
                        image_path=frame.image_path,
                        width=frame.width,
                        height=frame.height,
                        processing_status=frame.processing_status,
                    )
                )

                db.commit()

            except Exception:
                db.rollback()
                raise

    def save_selected(self, frame: SelectedFrame, received_at: datetime | None = None):
        """Save JPEG and metadata; compensate if database persistence fails."""
        if self.image_store is None:
            raise RuntimeError("ImageStore is required")

        VisualFrame, *_ = _orm()
        received_at = received_at or frame.captured_at
        validate_timestamp(received_at)

        with self.session_factory() as db:
            existing = db.get(VisualFrame, frame.frame_id)

            if existing is not None:
                if existing.session_id != frame.session_id:
                    raise ValueError("frame_id belongs to another session")

                existing_time = existing.captured_at

                if (
                    existing_time.tzinfo is None
                    or existing_time.utcoffset() is None
                ):
                    raise ValueError("Database returned a timezone-naive timestamp")

                if (
                    existing_time.astimezone(timezone.utc) != frame.captured_at
                    or existing.width != frame.image.shape[1]
                    or existing.height != frame.image.shape[0]
                ):
                    raise ValueError(
                        "frame_id conflicts with existing frame metadata"
                    )

                if not self.image_store.matches_image(
                    frame.frame_id, frame.image
                ):
                    raise ValueError(
                        "frame_id conflicts with existing image content"
                    )

                return _record(existing)

            key = self.image_store.save(frame.frame_id, frame.image)

            try:
                row = VisualFrame(
                    frame_id=frame.frame_id,
                    session_id=frame.session_id,
                    captured_at=frame.captured_at,
                    received_at=received_at,
                    image_path=key,
                    width=frame.image.shape[1],
                    height=frame.image.shape[0],
                    sharpness_score=frame.sharpness_score,
                    novelty_score=frame.novelty_score,
                    information_score=frame.information_score,
                    processing_status="pending",
                )

                try:
                    db.add(row)
                    db.flush()
                except Exception as error:
                    try:
                        db.rollback()
                    except Exception as rollback_error:
                        error.add_note(
                            f"Rollback failed; JPEG preserved: {rollback_error}"
                        )
                        raise error from rollback_error

                    try:
                        self.image_store.delete(frame.frame_id)
                    except Exception as cleanup_error:
                        error.add_note(
                            f"JPEG cleanup failed: {cleanup_error}"
                        )

                    raise

                try:
                    db.commit()
                except Exception:
                    # The server may have committed before the connection failed.
                    # Preserve the image for reconciliation when commit is uncertain.
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    raise

            except Exception:
                raise

            # Keep this outside the exception handler:
            # a response error after commit must not delete the saved JPEG.
            return _record(row)

    def get(self, session_id: UUID, frame_id: UUID):
        _uuid(session_id, "session_id")
        _uuid(frame_id, "frame_id")

        VisualFrame, *_ = _orm()

        with self.session_factory() as db:
            row = db.scalar(
                select(VisualFrame).where(
                    VisualFrame.session_id == session_id,
                    VisualFrame.frame_id == frame_id,
                )
            )

            return _record(row) if row else None

    def get_by_session(self, session_id: UUID) -> Sequence[FrameRecord]:
        return self.list_frames(session_id)

    def list_frames(self, session_id: UUID, *, limit=100, cursor=None, start=None, end=None):
        _uuid(session_id, "session_id")

        if not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be 1..500")

        if start is not None:
            validate_timestamp(start)

        if end is not None:
            validate_timestamp(end)

        if cursor is not None:
            moment, frame_id = cursor
            validate_timestamp(moment)
            _uuid(frame_id, "cursor frame_id")

        VisualFrame, *_ = _orm()
        query = select(VisualFrame).where(VisualFrame.session_id == session_id)

        if start is not None:
            query = query.where(VisualFrame.captured_at >= start)

        if end is not None:
            query = query.where(VisualFrame.captured_at <= end)

        if cursor is not None:
            moment, frame_id = cursor

            query = query.where(
                or_(
                    VisualFrame.captured_at < moment,
                    and_(
                        VisualFrame.captured_at == moment,
                        VisualFrame.frame_id < frame_id,
                    ),
                )
            )

        query = query.order_by(
            VisualFrame.captured_at.desc(),
            VisualFrame.frame_id.desc(),
        ).limit(limit)

        with self.session_factory() as db:
            return [_record(row) for row in db.scalars(query).all()]

    def add_ocr(self, session_id: UUID, frame_id: UUID, items: Sequence[OCRResult], ids=None):
        VisualFrame, FrameOCR, *_ = _orm()
        ids = list(ids) if ids is not None else [uuid4() for _ in items]

        if len(ids) != len(items):
            raise ValueError("IDs and OCR items differ")

        with self.session_factory() as db:
            exists = db.scalar(
                select(VisualFrame.frame_id).where(
                    VisualFrame.session_id == session_id,
                    VisualFrame.frame_id == frame_id,
                )
            )

            if exists is None:
                return False

            try:
                for item, item_id in zip(items, ids):
                    _uuid(item_id, "ocr_id")
                    existing_item = db.get(FrameOCR, item_id)

                    if existing_item is not None:
                        if existing_item.frame_id != frame_id:
                            raise ValueError("OCR identifier belongs to another frame")
                        continue

                    db.add(
                        FrameOCR(
                            ocr_id=item_id,
                            frame_id=frame_id,
                            text=item.text,
                            normalized_text=item.normalized_text,
                            language=item.language,
                            confidence=item.confidence,
                            bounding_box=_box(item.bounding_box),
                        )
                    )

                db.commit()
                return True

            except Exception:
                db.rollback()
                raise

    def add_objects(self, session_id: UUID, frame_id: UUID, items: Sequence[DetectionResult], ids=None):
        VisualFrame, _, FrameObject, *_ = _orm()
        ids = list(ids) if ids is not None else [uuid4() for _ in items]

        if len(ids) != len(items):
            raise ValueError("IDs and detections differ")

        with self.session_factory() as db:
            exists = db.scalar(
                select(VisualFrame.frame_id).where(
                    VisualFrame.session_id == session_id,
                    VisualFrame.frame_id == frame_id,
                )
            )

            if exists is None:
                return False

            try:
                for item, item_id in zip(items, ids):
                    _uuid(item_id, "detection_id")
                    existing_item = db.get(FrameObject, item_id)

                    if existing_item is not None:
                        if existing_item.frame_id != frame_id:
                            raise ValueError(
                                "Detection identifier belongs to another frame"
                            )
                        continue

                    db.add(
                        FrameObject(
                            detection_id=item_id,
                            frame_id=frame_id,
                            label=item.label,
                            confidence=item.confidence,
                            bounding_box=_box(item.bounding_box),
                            model_name=item.model_name,
                        )
                    )

                db.commit()
                return True

            except Exception:
                db.rollback()
                raise

    def get_annotations(self, session_id: UUID, frame_id: UUID):
        VisualFrame, FrameOCR, FrameObject, *_ = _orm()

        with self.session_factory() as db:
            exists = db.scalar(
                select(VisualFrame.frame_id).where(
                    VisualFrame.session_id == session_id,
                    VisualFrame.frame_id == frame_id,
                )
            )

            if exists is None:
                return None

            ocr = db.scalars(
                select(FrameOCR).where(FrameOCR.frame_id == frame_id)
            ).all()

            objects = db.scalars(
                select(FrameObject).where(FrameObject.frame_id == frame_id)
            ).all()

            return {
                "ocr": [
                    {
                        "text": item.text,
                        "normalized_text": item.normalized_text,
                        "confidence": item.confidence,
                        "language": item.language,
                        "bounding_box": item.bounding_box,
                    }
                    for item in ocr
                ],
                "objects": [
                    {
                        "label": item.label,
                        "confidence": item.confidence,
                        "model_name": item.model_name,
                        "bounding_box": item.bounding_box,
                    }
                    for item in objects
                ],
            }

    def set_status(self, session_id: UUID, frame_id: UUID, status: str):
        if status not in ("pending", "processing", "completed", "failed"):
            raise ValueError("Invalid status")

        VisualFrame, *_ = _orm()

        with self.session_factory() as db:
            row = db.scalar(
                select(VisualFrame).where(
                    VisualFrame.session_id == session_id,
                    VisualFrame.frame_id == frame_id,
                )
            )

            if row is None:
                return False

            row.processing_status = status

            if status in ("completed", "failed"):
                row.processed_at = datetime.now(timezone.utc)

            db.commit()
            return True

    def set_embedding(
        self,
        session_id: UUID,
        frame_id: UUID,
        vector,
        *,
        model_name: str,
        model_revision: str,
        expected_dim: int,
        allow_model_rebuild: bool = False,
    ):
        if not model_name or not model_revision or expected_dim <= 0:
            raise ValueError("Valid embedding model identity, revision and dimension required")

        array = np.asarray(vector, dtype=np.float32)

        if (
            array.ndim != 1
            or array.size != expected_dim
            or not np.isfinite(array).all()
        ):
            raise ValueError("Embedding dimension or values invalid")

        VisualFrame, *_ = _orm()

        with self.session_factory() as db:
            row = db.scalar(
                select(VisualFrame).where(
                    VisualFrame.session_id == session_id,
                    VisualFrame.frame_id == frame_id,
                )
            )

            if row is None:
                return False

            existing_identity = (row.embedding_model, row.embedding_model_revision)
            requested_identity = (model_name, model_revision)
            if (
                row.embedding_model is not None
                and existing_identity != requested_identity
                and not allow_model_rebuild
            ):
                raise ValueError("Incompatible embedding model")

            row.embedding = array.tolist()
            row.embedding_model = model_name
            row.embedding_model_revision = model_revision

            db.commit()
            return True

    def list_embedding_candidates(
        self,
        session_id: UUID,
        *,
        model_name: str,
        model_revision: str,
        limit: int = 100,
    ) -> list[UUID]:
        """Return session-scoped frames missing this exact embedding version."""
        _uuid(session_id, "session_id")
        if not model_name or not model_revision:
            raise ValueError("Embedding model identity and revision are required")
        if not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be 1..500")

        VisualFrame, *_ = _orm()
        query = (
            select(VisualFrame.frame_id)
            .where(
                VisualFrame.session_id == session_id,
                or_(
                    VisualFrame.embedding.is_(None),
                    VisualFrame.embedding_model != model_name,
                    VisualFrame.embedding_model_revision != model_revision,
                ),
            )
            .order_by(VisualFrame.captured_at.asc(), VisualFrame.frame_id.asc())
            .limit(limit)
        )
        with self.session_factory() as db:
            return list(db.scalars(query).all())

    def delete_frame(self, session_id: UUID, frame_id: UUID):
        VisualFrame, *_ = _orm()

        with self.session_factory() as db:
            row = db.scalar(
                select(VisualFrame).where(
                    VisualFrame.session_id == session_id,
                    VisualFrame.frame_id == frame_id,
                )
            )

            if row is None:
                return False

            # Remove protected bytes while the scoped DB row still proves the
            # session relationship. If unlink fails, metadata remains intact and
            # the caller can retry. If the following commit fails, the row is a
            # detectable missing-file inconsistency and a retry is idempotent.
            if self.image_store is not None:
                self.image_store.delete(frame_id)

            db.delete(row)
            try:
                db.commit()
            except Exception:
                db.rollback()
                raise

        return True

    def delete_session_frames(self, session_id: UUID):
        _uuid(session_id, "session_id")
        deleted = 0

        # Fetch in pages rather than loading the entire session at once.
        while True:
            page = self.list_frames(session_id, limit=200)

            if not page:
                break

            for record in page:
                if self.delete_frame(session_id, record.frame_id):
                    deleted += 1

        return deleted

    def list_expired_frames(self, cutoff: datetime, *, limit: int = 200,
                            cursor=None, session_id: UUID | None = None):
        """Return one bounded oldest-first page for retention processing.

        ``created_at`` is the trusted server-side persistence timestamp; client
        capture clocks cannot extend or prematurely shorten the retention age.
        """
        validate_timestamp(cutoff)
        if not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be 1..1000")
        if session_id is not None:
            _uuid(session_id, "session_id")
        VisualFrame, *_, Session = _orm()
        query = (select(VisualFrame)
                 .join(Session, Session.id == VisualFrame.session_id)
                 .where(VisualFrame.created_at <= cutoff,
                        # Once the session stopped no worker touches its
                        # frames, so never-analysed (pending) frames expire too.
                        Session.status.in_(("stopped", "failed"))))
        if session_id is not None:
            query = query.where(VisualFrame.session_id == session_id)
        if cursor is not None:
            created_at, frame_id = cursor
            validate_timestamp(created_at)
            _uuid(frame_id, "cursor frame_id")
            query = query.where(or_(
                VisualFrame.created_at > created_at,
                and_(VisualFrame.created_at == created_at,
                     VisualFrame.frame_id > frame_id),
            ))
        query = query.order_by(VisualFrame.created_at.asc(), VisualFrame.frame_id.asc()).limit(limit)
        with self.session_factory() as db:
            return [ExpiredFrame(row.session_id, row.frame_id,
                                 row.created_at.astimezone(timezone.utc))
                    for row in db.scalars(query).all()]
