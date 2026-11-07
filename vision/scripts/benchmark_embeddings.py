"""Benchmark session-scoped exact and HNSW cosine retrieval.

Run after configuring and enabling the local embedding model:
  python -m vision.scripts.benchmark_embeddings --session-id <UUID>
"""
from __future__ import annotations

import argparse
import os
from time import perf_counter
from uuid import UUID

from sqlalchemy import text

from vision.config.settings import VisionSettings
from vision.embeddings.embedding_service import EmbeddingModelSpec, SentenceTransformerEmbeddingService


DEFAULT_QUERIES = (
    "Where did I see a book?",
    "Où est le livre ?",
    "Where is the exit sign?",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", required=True, type=UUID)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--query", action="append", dest="queries")
    return parser.parse_args()


def vector_literal(vector) -> str:
    # This is generated locally from a finite NumPy vector, not from user text.
    return "[" + ",".join(f"{float(value):.8g}" for value in vector) + "]"


def run_query(connection, session_id: UUID, vector: str, limit: int, *, indexed: bool):
    if indexed:
        connection.execute(text("SET LOCAL enable_seqscan = off"))
        connection.execute(text("SET LOCAL hnsw.ef_search = 100"))
    started = perf_counter()
    rows = connection.execute(
        text("""
            SELECT frame_id, embedding <=> CAST(:embedding AS vector) AS cosine_distance
            FROM visual_frames
            WHERE session_id = :session_id AND embedding IS NOT NULL
            ORDER BY embedding <=> CAST(:embedding AS vector), frame_id
            LIMIT :limit
        """),
        {"embedding": vector, "session_id": session_id, "limit": limit},
    ).all()
    return [(str(row.frame_id), float(row.cosine_distance)) for row in rows], (perf_counter() - started) * 1000


def planner_uses_hnsw(connection, session_id: UUID, vector: str, limit: int) -> bool:
    """Report whether the planner chose HNSW for this scoped collection.

    A small session normally uses the session B-tree plus exact distance sort;
    that is the desired correctness fallback, not an error.
    """
    plan = connection.execute(
        text("""
            EXPLAIN (COSTS OFF)
            SELECT frame_id
            FROM visual_frames
            WHERE session_id = :session_id AND embedding IS NOT NULL
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
        """),
        {"embedding": vector, "session_id": session_id, "limit": limit},
    ).scalars().all()
    return any("ix_visual_frames_embedding_hnsw" in line for line in plan)


def main() -> int:
    args = parse_args()
    if not 1 <= args.limit <= 50:
        raise SystemExit("--limit must be 1..50")
    settings = VisionSettings.from_env()
    if not settings.embedding_enabled:
        raise SystemExit("Set VISION_EMBEDDING_ENABLED=true before benchmarking")
    os.environ.setdefault("DATABASE_URL", settings.database_url)
    from database.session import get_engine

    service = SentenceTransformerEmbeddingService(
        EmbeddingModelSpec(
            identifier=str(settings.embedding_model_path or settings.embedding_model),
            revision=settings.embedding_model_revision or "",
            device=settings.embedding_device,
            local_files_only=settings.embedding_local_files_only,
        )
    )
    queries = args.queries or list(DEFAULT_QUERIES)
    with get_engine().connect() as connection:
        available = connection.execute(
            text("SELECT count(*) FROM visual_frames WHERE session_id = :session_id AND embedding IS NOT NULL"),
            {"session_id": args.session_id},
        ).scalar_one()
        if not available:
            raise SystemExit("No indexed evidence exists for this session")
        print(f"session={args.session_id} indexed_frames={available}")
        for query in queries:
            encoded = service.encode_with_metadata(query)
            literal = vector_literal(encoded.vector)
            exact, exact_ms = run_query(connection, args.session_id, literal, args.limit, indexed=False)
            indexed, indexed_ms = run_query(connection, args.session_id, literal, args.limit, indexed=True)
            hnsw_used = planner_uses_hnsw(connection, args.session_id, literal, args.limit)
            print(f"query={query!r}")
            print(f"embedding_ms={encoded.latency_ms:.2f} exact_ms={exact_ms:.2f} indexed_ms={indexed_ms:.2f}")
            print(f"exact={exact}")
            print(f"planner_constrained={indexed}")
            print(f"planner_uses_hnsw={hnsw_used}")
            print(f"same_order={exact == indexed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
