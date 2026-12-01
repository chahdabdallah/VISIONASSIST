"""Read-only reconciliation of protected frame files and database records."""

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, func

from vision.storage.orm_models import VisualFrame
from vision.storage.repository import _session_factory


@dataclass(frozen=True)
class OrphanedImage:
    frame_id: UUID
    filename: str
    age_seconds: float


@dataclass(frozen=True)
class ReconciliationReport:
    scanned: int
    referenced: int
    orphaned: tuple[OrphanedImage, ...]
    invalid_filenames: tuple[str, ...]


@dataclass(frozen=True)
class IntegrityReport:
    checked_at_utc: str
    frame_count: int
    ocr_count: int
    object_count: int
    processing_event_count: int
    missing_images: tuple[str, ...]
    orphaned_images: tuple[OrphanedImage, ...]
    invalid_filenames: tuple[str, ...]
    incomplete_frames: int
    expired_frames: int
    storage_bytes: int


def scan_orphaned_images(
    storage_directory: str | Path,
    session_factory=None,
) -> ReconciliationReport:
    """Find unreferenced UUID JPEGs without modifying files or database rows."""

    root = Path(storage_directory).expanduser().resolve()

    if not root.is_dir():
        raise FileNotFoundError("Image storage directory does not exist")

    factory = session_factory or _session_factory()
    now = datetime.now(timezone.utc)

    scanned = 0
    referenced = 0
    orphaned = []
    invalid = []

    with factory() as db:
        for path in root.iterdir():
            if not path.is_file() or path.suffix.lower() != ".jpg":
                continue

            scanned += 1

            try:
                frame_id = UUID(path.stem)
            except ValueError:
                invalid.append(path.name)
                continue

            record = db.scalar(
                select(VisualFrame.frame_id).where(
                    VisualFrame.frame_id == frame_id
                )
            )

            if record is not None:
                referenced += 1
                continue

            try:
                modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            except FileNotFoundError:
                # Concurrent authorized deletion: the next scan will see the
                # stable state, and this read-only pass reports no false orphan.
                continue

            age_seconds = max(
                0.0,
                (now - modified).total_seconds(),
            )

            orphaned.append(
                OrphanedImage(
                    frame_id=frame_id,
                    filename=path.name,
                    age_seconds=age_seconds,
                )
            )

    return ReconciliationReport(
        scanned=scanned,
        referenced=referenced,
        orphaned=tuple(orphaned),
        invalid_filenames=tuple(invalid),
    )


def inspect_integrity(storage_directory: str | Path, *, retention_hours: int = 24,
                      incomplete_after: timedelta = timedelta(minutes=10),
                      session_id: UUID | None = None, session_factory=None,
                      now: datetime | None = None, page_size: int = 250) -> IntegrityReport:
    """Read-only metadata/filesystem audit; never reads or returns image bytes."""
    from vision.storage.orm_models import FrameOCR, FrameObject, VisionProcessingEvent
    from backend.app.models.identity import Session

    root = Path(storage_directory).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError("Image storage directory does not exist")
    if isinstance(retention_hours, bool) or not isinstance(retention_hours, int) or retention_hours < 0:
        raise ValueError("retention_hours must be nonnegative")
    if not isinstance(page_size, int) or not 1 <= page_size <= 1000:
        raise ValueError("page_size must be 1..1000")
    if session_id is not None and not isinstance(session_id, UUID):
        raise TypeError("session_id must be UUID")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ValueError("now must be UTC-aware")
    factory = session_factory or _session_factory()
    cutoff = now - timedelta(hours=retention_hours)
    incomplete_cutoff = now - incomplete_after
    missing, frames = [], 0
    incomplete = expired = 0
    # Keyset iteration bounds memory even for long-running installations.
    cursor = None
    with factory() as db:
        while True:
            query = (select(VisualFrame.frame_id, VisualFrame.image_path,
                            VisualFrame.processing_status, VisualFrame.created_at,
                            Session.status)
                     .join(Session, Session.id == VisualFrame.session_id))
            if session_id is not None:
                query = query.where(VisualFrame.session_id == session_id)
            if cursor is not None:
                query = query.where(VisualFrame.frame_id > cursor)
            page = db.execute(query.order_by(VisualFrame.frame_id).limit(page_size)).all()
            if not page:
                break
            for frame_id, image_path, status, created_at, session_status in page:
                frames += 1
                cursor = frame_id
                # Stored paths must remain a plain UUID filename under root.
                if image_path != f"{frame_id}.jpg" or not (root / image_path).is_file():
                    missing.append(str(frame_id))
                if status in ("pending", "processing") and created_at <= incomplete_cutoff:
                    incomplete += 1
                if (created_at <= cutoff and session_status in ("stopped", "failed")
                        and status in ("completed", "failed")):
                    expired += 1

        def count_for(model, frame_column=None):
            query = select(func.count()).select_from(model)
            if session_id is not None:
                if model is VisionProcessingEvent:
                    query = query.where(model.session_id == session_id)
                elif frame_column is not None:
                    query = query.join(VisualFrame, frame_column == VisualFrame.frame_id).where(
                        VisualFrame.session_id == session_id
                    )
            return int(db.scalar(query) or 0)

        ocr_count = count_for(FrameOCR, FrameOCR.frame_id)
        object_count = count_for(FrameObject, FrameObject.frame_id)
        event_count = count_for(VisionProcessingEvent)

    storage_bytes = sum(p.stat().st_size for p in root.iterdir() if p.is_file())
    orphan_report = (
        scan_orphaned_images(root, session_factory=factory)
        if session_id is None else None
    )
    # A session-scoped audit cannot safely attribute unreferenced files, so
    # report no global orphan list in that mode.
    return IntegrityReport(
        checked_at_utc=now.isoformat(), frame_count=frames,
        ocr_count=ocr_count, object_count=object_count,
        processing_event_count=event_count, missing_images=tuple(missing),
        orphaned_images=orphan_report.orphaned if orphan_report else (),
        invalid_filenames=orphan_report.invalid_filenames if orphan_report else (),
        incomplete_frames=incomplete, expired_frames=expired,
        storage_bytes=storage_bytes,
    )


def repair_stale_orphaned_images(storage_directory: str | Path, *,
                                minimum_age: timedelta = timedelta(minutes=10),
                                dry_run: bool = True,
                                session_factory=None,
                                now: datetime | None = None) -> dict:
    """Remove only UUID JPEGs with no DB reference and a conservative age.

    This is deliberately global because an unreferenced image has no remaining
    session ownership record. Callers must explicitly request apply mode.
    """
    if minimum_age < timedelta(minutes=1):
        raise ValueError("minimum_age must be at least one minute")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ValueError("now must be UTC-aware")
    root = Path(storage_directory).expanduser().resolve()
    report = scan_orphaned_images(root, session_factory=session_factory)
    eligible = [item for item in report.orphaned
                if item.age_seconds >= minimum_age.total_seconds()]
    removed, failures = [], []
    if not dry_run:
        for item in eligible:
            path = root / item.filename
            # Re-check the database relationship immediately before removal to
            # avoid deleting a file whose metadata commit completed after scan.
            factory = session_factory or _session_factory()
            with factory() as db:
                still_orphaned = db.scalar(select(VisualFrame.frame_id).where(
                    VisualFrame.frame_id == item.frame_id
                )) is None
            if not still_orphaned:
                continue
            try:
                path.unlink(missing_ok=True)
                removed.append(item.filename)
            except OSError:
                failures.append(item.filename)
    return {"dry_run": dry_run, "eligible_count": len(eligible),
            "removed_count": len(removed), "failed_count": len(failures),
            "eligible": [item.filename for item in eligible],
            "failed": failures,
            "minimum_age_seconds": minimum_age.total_seconds()}
