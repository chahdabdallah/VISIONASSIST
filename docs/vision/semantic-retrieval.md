# Semantic Embedding Index

## Scope

Member 2's Sprint 3 Task 1 converts actual OCR strings and YOLOX object labels
from persisted `visual_frames` into normalized multilingual vectors. It does
not create public endpoints, infer unobserved scene details, or replace the
later hybrid retrieval service.

## Model and vector contract

- Model family: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.
- Vector dimension: 384.
- Similarity: cosine distance; stored vectors are L2-normalized.
- Every enabled deployment must set `VISION_EMBEDDING_MODEL_REVISION` to the
  reviewed immutable model revision used to populate the local cache.
- The worker uses CPU by default. GPU use requires separate measured evidence.
- `VISION_EMBEDDING_LOCAL_FILES_ONLY=true` is the default, so normal service
  startup never downloads large model weights.

The database records `embedding_model` and `embedding_model_revision` next to
each vector. The migration changes `embedding` to `vector(384)`, rejects an
existing vector of another dimension, and creates a partial HNSW cosine index.
Exact cosine queries remain available and are preferred for small collections
or when an approximate-index comparison is required.

## Evidence text

Searchable text is deterministic and evidence-bound:

```text
OCR: Entrée principale; Salle 204
Objects: chair; door
```

OCR regions are ordered top-to-bottom then left-to-right; object labels are
case-insensitively deduplicated and sorted. Accented text is preserved. Empty
OCR/object observations receive no embedding, so they cannot create a
misleading semantic match.

## Migration and controlled rebuild

Apply the shared Alembic revision before enabling embedding generation:

```powershell
Set-Location database
..\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
```

The command is intentionally session scoped and dry-run by default:

```powershell
.\.venv\Scripts\python.exe -m vision.scripts.rebuild_embeddings --session-id <UUID>
.\.venv\Scripts\python.exe -m vision.scripts.rebuild_embeddings --session-id <UUID> --apply
```

Changing a recorded model revision needs explicit `--allow-model-rebuild`.
Rebuilds reuse existing OCR/object rows and replace only derived embeddings;
they never create frames or alter source observations.

## Operational limits

Embedding generation runs in the vision worker's processing thread, never the
LiveKit receive loop. A missing local checkpoint, model error, or invalid
vector is logged as a recoverable indexing failure while the actual processed
frame remains stored. Real English/French semantic quality, HNSW-vs-exact
comparison, database timing, model load memory, and live phone-frame evidence
must be measured and recorded before Task 1 can be accepted as production
verified.

## Task 2 retrieval interface

`vision.retrieval.retrieval_service.MultimediaRetrievalService` is the internal
session-scoped interface consumed by Member 3. It returns `RetrievalEvidence`
records for timeline, time-range, OCR, object, semantic and hybrid retrieval.
Hybrid search uses reciprocal-rank fusion, records contributing signals, and
marks semantic-only candidates as weak rather than treating cosine similarity
as proof. Image references are `frame:<UUID>` tokens for trusted backend image
resolution, never filesystem paths or public URLs.
