"""Controlled, session-scoped regeneration of missing/outdated embeddings.

Usage (after applying the semantic-index migration):
  python -m vision.scripts.rebuild_embeddings --session-id <UUID> --apply
"""
from __future__ import annotations

import argparse
import os
from uuid import UUID

from vision.config.settings import VisionSettings
from vision.embeddings.embedding_service import EmbeddingModelSpec, SentenceTransformerEmbeddingService
from vision.storage.repository import PostgreSQLFrameRepository


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", required=True, type=UUID)
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--apply", action="store_true", help="Persist regenerated embeddings")
    parser.add_argument(
        "--allow-model-rebuild", action="store_true",
        help="Allow replacing embeddings from another recorded model revision",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not 1 <= args.batch_size <= 500:
        raise SystemExit("--batch-size must be 1..500")
    settings = VisionSettings.from_env()
    if not settings.embedding_enabled:
        raise SystemExit("Set VISION_EMBEDDING_ENABLED=true before rebuilding")
    # The shared SQLAlchemy repository is intentionally configured through the
    # backend-owned DATABASE_URL name. Mirror the validated vision setting only
    # for this trusted local maintenance process.
    os.environ.setdefault("DATABASE_URL", settings.database_url)
    service = SentenceTransformerEmbeddingService(
        EmbeddingModelSpec(
            identifier=str(settings.embedding_model_path or settings.embedding_model),
            revision=settings.embedding_model_revision or "",
            device=settings.embedding_device,
            local_files_only=settings.embedding_local_files_only,
        )
    )
    repository = PostgreSQLFrameRepository()
    frame_ids = repository.list_embedding_candidates(
        args.session_id,
        model_name=service.model_identity,
        model_revision=service.model_revision,
        limit=args.batch_size,
    )
    if not args.apply:
        print(f"Dry run: {len(frame_ids)} frame(s) need this embedding version.")
        return 0

    rebuilt = 0
    skipped = 0
    for frame_id in frame_ids:
        annotations = repository.get_annotations(args.session_id, frame_id)
        if annotations is None:
            skipped += 1
            continue
        result = service.index_observation(
            repository, args.session_id, frame_id,
            annotations["ocr"], annotations["objects"],
            allow_model_rebuild=args.allow_model_rebuild,
        )
        rebuilt += result is not None
        skipped += result is None
    print(f"Rebuilt {rebuilt} embedding(s); skipped {skipped} empty/deleted observation(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
