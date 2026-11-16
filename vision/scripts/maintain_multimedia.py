"""Read-only integrity report and explicit, bounded visual retention cleanup."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from uuid import UUID

from vision.config.settings import VisionSettings
from vision.storage.image_store import ImageStore
from vision.storage.reconciliation import inspect_integrity, repair_stale_orphaned_images
from vision.storage.repository import PostgreSQLFrameRepository
from vision.storage.retention import FrameRetentionService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", type=UUID, help="Limit database checks to one session")
    parser.add_argument("--apply-retention", action="store_true",
                        help="Delete expired visual frames; default operation is read-only")
    parser.add_argument("--repair-orphans", action="store_true",
                        help="Inspect and remove stale unreferenced UUID JPEGs")
    parser.add_argument("--confirm-delete", action="store_true",
                        help="Required with --apply-retention or --repair-orphans")
    parser.add_argument("--max-batches", type=int,
                        help="Bound work for this invocation")
    args = parser.parse_args()
    if args.confirm_delete and not (args.apply_retention or args.repair_orphans):
        parser.error("--confirm-delete requires a deletion option")
    if (args.apply_retention or args.repair_orphans) and not args.confirm_delete:
        parser.error("deletion requires --confirm-delete")
    settings = VisionSettings.from_env()
    store = ImageStore(settings.image_storage_directory)
    repository = PostgreSQLFrameRepository(store)
    report = inspect_integrity(
        store.root, retention_hours=settings.retention_hours,
        session_id=args.session_id,
    )
    print(json.dumps({"integrity": asdict(report)}, default=str, indent=2))
    result = FrameRetentionService(
        repository, retention_hours=settings.retention_hours,
        batch_size=settings.retention_batch_size,
    ).run(dry_run=not args.apply_retention, session_id=args.session_id,
          max_batches=args.max_batches)
    print(json.dumps({"retention": asdict(result)}, default=str, indent=2))
    if args.repair_orphans:
        repair = repair_stale_orphaned_images(
            store.root, dry_run=False,
        )
        print(json.dumps({"orphan_repair": repair}, indent=2))


if __name__ == "__main__":
    main()
