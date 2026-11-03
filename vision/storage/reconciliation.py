"""Read-only reconciliation of protected frame files and database records."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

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

            modified = datetime.fromtimestamp(
                path.stat().st_mtime,
                tz=timezone.utc,
            )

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
