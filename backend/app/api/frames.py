"""Authenticated dashboard access to selected-frame metadata and images."""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from backend.app.api.auth import current_user
from backend.app.api.question_history import require_owned_session
from backend.app.models.identity import Session, User
from backend.app.services.dashboard_pagination import decode_cursor, encode_cursor, utc
from database.session import get_session
from vision.storage.orm_models import VisualFrame
from vision.storage.repository import PostgreSQLFrameRepository


router = APIRouter()
_PRIVATE_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "Vary": "Authorization",
}


class OCRItem(BaseModel):
    text: str
    confidence: float
    bounding_box: list[float]


class ObjectItem(BaseModel):
    label: str
    confidence: float
    bounding_box: list[float]


class FrameItem(BaseModel):
    frame_id: uuid.UUID
    session_id: uuid.UUID
    captured_at: datetime
    processing_status: Literal["pending", "processing", "completed", "failed"]
    width: int
    height: int
    image_url: str
    ocr: list[OCRItem]
    objects: list[ObjectItem]


class FramePage(BaseModel):
    items: list[FrameItem]
    next_cursor: str | None


def get_frame_repository(db: DBSession = Depends(get_session)):
    # Reuse the request transaction; the repository remains storage-only.
    @contextmanager
    def factory():
        yield db
    return PostgreSQLFrameRepository(session_factory=factory)


def owned_frame_session(db: DBSession, frame_id: uuid.UUID, user_id: uuid.UUID) -> uuid.UUID:
    session_id = db.scalar(
        select(VisualFrame.session_id)
        .join(Session, Session.id == VisualFrame.session_id)
        .where(VisualFrame.frame_id == frame_id, Session.user_id == user_id)
    )
    if session_id is None:
        raise HTTPException(status_code=404, detail="Frame not found.")
    return session_id


def frame_item(repository: PostgreSQLFrameRepository, record, session_id: uuid.UUID) -> FrameItem | None:
    if record.session_id != session_id:
        raise HTTPException(status_code=503, detail="Frame metadata unavailable.")
    annotations = repository.get_annotations(session_id, record.frame_id)
    if annotations is None:
        return None
    return FrameItem(
        frame_id=record.frame_id,
        session_id=record.session_id,
        captured_at=utc(record.captured_at),
        processing_status=record.processing_status,
        width=record.width,
        height=record.height,
        image_url=f"/api/v1/frames/{record.frame_id}/image",
        ocr=[OCRItem(text=item["text"], confidence=item["confidence"], bounding_box=item["bounding_box"]) for item in annotations["ocr"]],
        objects=[ObjectItem(label=item["label"], confidence=item["confidence"], bounding_box=item["bounding_box"]) for item in annotations["objects"]],
    )


def filter_time(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    try:
        return utc(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="Time filters must include a timezone.") from None


@router.get("/frames", response_model=FramePage)
def list_frames(
    response: Response,
    session_id: uuid.UUID,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None, max_length=2048),
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    repository: PostgreSQLFrameRepository = Depends(get_frame_repository),
):
    require_owned_session(db, session_id, user.id)
    start, end = filter_time(start_time), filter_time(end_time)
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="Invalid time range.")
    filters = {"start_time": start.isoformat() if start else None, "end_time": end.isoformat() if end else None}
    position = decode_cursor(cursor, "frames", session_id, filters=filters)
    records = repository.list_frames(session_id, limit=limit + 1, cursor=position, start=start, end=end)
    page = records[:limit]
    items = [item for record in page if (item := frame_item(repository, record, session_id)) is not None]
    next_cursor = None
    if len(records) > limit and page:
        last = page[-1]
        next_cursor = encode_cursor("frames", session_id, last.captured_at, last.frame_id, filters=filters)
    response.headers["Cache-Control"] = "private, no-store"
    return FramePage(items=items, next_cursor=next_cursor)


@router.get("/frames/{frame_id}", response_model=FrameItem)
def get_frame(
    frame_id: uuid.UUID,
    response: Response,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    repository: PostgreSQLFrameRepository = Depends(get_frame_repository),
):
    session_id = owned_frame_session(db, frame_id, user.id)
    record = repository.get(session_id, frame_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Frame not found.")
    item = frame_item(repository, record, session_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Frame not found.")
    response.headers["Cache-Control"] = "private, no-store"
    return item


def get_image_store():
    from pathlib import Path
    from vision.storage.image_store import ImageStore
    # Same folder the vision worker saves frames to (and the answer pipeline
    # reads from): %LOCALAPPDATA%\VISIONASSIST\frames unless overridden.
    # The old default "vision/data/frames" was always empty, so every
    # dashboard image showed "Image unavailable or expired".
    return ImageStore(os.environ.get(
        "VISION_IMAGE_STORAGE_DIR",
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VISIONASSIST" / "frames",
    ))


@router.get("/frames/{frame_id}/image")
def get_frame_image(
    frame_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
    repository: PostgreSQLFrameRepository = Depends(get_frame_repository),
):
    # Authorize and validate metadata before creating a storage resource.
    session_id = owned_frame_session(db, frame_id, user.id)
    record = repository.get(session_id, frame_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Frame not found.")
    if record.width <= 0 or record.height <= 0 or record.width * record.height > 16_000_000:
        raise HTTPException(status_code=503, detail="Image unavailable.", headers=_PRIVATE_HEADERS)
    try:
        import cv2
        image = get_image_store().load(frame_id)
        if image is None:
            raise HTTPException(status_code=404, detail="Image unavailable.", headers=_PRIVATE_HEADERS)
        if image.ndim != 3 or image.shape != (record.height, record.width, 3):
            raise HTTPException(status_code=503, detail="Image unavailable.", headers=_PRIVATE_HEADERS)
        success, encoded = cv2.imencode(".jpg", image)
        if not success or encoded.nbytes > 10 * 1024 * 1024:
            raise HTTPException(status_code=503, detail="Image unavailable.", headers=_PRIVATE_HEADERS)
        content = encoded.tobytes()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Image unavailable.", headers=_PRIVATE_HEADERS) from None
    # A concurrent deletion must not let an already-authorized response leak.
    owned_frame_session(db, frame_id, user.id)
    return Response(content=content, media_type="image/jpeg", headers=_PRIVATE_HEADERS)
