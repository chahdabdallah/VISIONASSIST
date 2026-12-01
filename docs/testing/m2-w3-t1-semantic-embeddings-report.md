# M2 W3 T1 Semantic Embeddings Report

## Implementation baseline

- Branch: `feature/m2-w3-t1-semantic-embeddings`.
- Model family: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.
- Vector dimension: 384, L2-normalized for cosine distance.
- Database migration: `d8b6f3a1c9e2`.
- Index: partial HNSW index using `vector_cosine_ops`; exact cosine search
  remains available as the correctness fallback.

## Verified local database results

- Test database: `visionassist_test`, PostgreSQL 16.14, pgvector 0.8.7.
- Applied migration: `d8b6f3a1c9e2`; `visual_frames.embedding` is `vector(384)`
  and `ix_visual_frames_embedding_hnsw` exists.
- Local cached model revision: `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`.
- Indexed an existing evidence-bearing session: 22 persisted frames received
  embeddings with that model/revision.
- Exact cosine and the planner-constrained comparison returned the same five
  frame IDs and distances for an English book query, French book query and an
  English exit-sign query.
- The tested session had no independently labeled exit-sign evidence. Its
  exit-sign query still produced distant candidates, confirming that cosine
  ranking is not proof of an observation and must be combined with Task 2
  keyword/time evidence and Member 3's grounded-answer policy.
- Measured query-model times: cold English query 25.7 s (includes model load),
  warm French query 641 ms, warm English query 221 ms. Exact SQL time was
  1.34-8.49 ms; the small session's constrained comparison was 0.72-34.45 ms.
- PostgreSQL confirmed it can plan a cosine ordering through the HNSW index.
  For this 22-frame session it correctly prefers the session B-tree plus exact
  sort, so exact search remains the preferred small-collection path.

The local unit/config/worker suite passed with 58 tests. The migration graph
reports one head, `d8b6f3a1c9e2`. Unit tests use a deterministic fake encoder
to validate text construction, French Unicode preservation, vector
shape/normalization, batch mapping, error handling, worker isolation and
versioned persistence without downloading a model.

## Required live verification before production acceptance

Before enabling embeddings for a production-like live worker, record:

- Sentence Transformers, PyTorch, PostgreSQL and pgvector versions.
- Development hardware and actual model-load memory.
- English/French and cross-language labeled evidence examples, including
  negative queries and misleading-similarity cases.
- Exact versus HNSW search ordering and latency on a collection large enough
  for PostgreSQL to choose HNSW under the session filter.
- Embedding throughput under the live processing workload.

The feature remains disabled by default in the checked-in environment example.
This prevents unreviewed model downloads and prevents unknown legacy vector
spaces from being mixed with the new 384-dimensional index.
