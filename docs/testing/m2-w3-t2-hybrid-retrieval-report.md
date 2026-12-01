# M2 W3 T2 Hybrid Retrieval Report

## Implemented internal contract

`MultimediaRetrievalService` is a trusted Python-only service. Every method
requires a UUID session scope and returns stable frame IDs, UTC capture time,
OCR regions, object metadata, processing status, ranked match signals, and a
backend-only `frame:<UUID>` image reference. It exposes no HTTP route and no
filesystem path.

Implemented methods are `get_frame`, cursor-paginated `list_frames`,
`search_by_time`, `search_by_keyword`, `search_by_objects`,
`search_semantic`, and reciprocal-rank-fusion `search_hybrid`.

## Automated checks

Focused retrieval, embedding, and repository contract tests passed: 20 tests.
They cover malformed input, UTC range validation, cursor scope/filter binding,
stable hybrid ranking, merged match signals, semantic-only weak-evidence
labeling, and protected image-reference formatting.

## Dedicated database smoke check

The verified Task 1 database session has 22 completed, 384-dimensional indexed
frames. On that session, paginated timeline retrieval returned three items and
a cursor; OCR keyword and object-label queries each returned three candidates.
The semantic SQL path was also exercised with a compatible deterministic vector
against the same stored embeddings. These checks establish data-contract and
session-scoping behavior, not retrieval-quality accuracy.

## Evaluation dataset

A dedicated-test-database synthetic evaluation collection was generated with
500 completed observations and 500 matching real local-model embeddings. Its
five independently labeled categories are Room 204, Bibliothèque, EXIT, bottle
and chair. The repeatable generator is
`vision.scripts.seed_retrieval_evaluation`; it uses a synthetic image reference
only for retrieval evaluation and is not presented as real visual evidence.

## Forty-query measured evaluation

The evaluation ran 40 independently labeled queries: ten Room 204 OCR queries,
ten Bibliothèque OCR queries, ten bottle object queries, and ten negative red
bicycle queries. Actual results were Precision@1 1.00, Precision@5 1.00, MRR
1.00, and negative-query accuracy 1.00. Recall@5 was 0.05 because each positive
category deliberately contains 100 relevant frames while each request returns
only five. Median database search latency was 12.87 ms and p95 was 17.65 ms.

These metrics validate exact OCR/object retrieval and no-evidence behavior on
the labeled synthetic collection. They do not claim scene-understanding quality
for semantic matching; that must use independently labeled real observations.

## Remaining evaluation evidence

Before declaring Task 2 search quality accepted, run the 40-query labeled
evaluation set over at least 500 synthetic or consented observations and record
Precision@1, Precision@5, Recall@5, MRR, negative-query accuracy, median/p95
latency, and exact-versus-HNSW behavior. Ground-truth labels must be authored
independently of retrieval output. This remains a verification dataset task,
not an API or implementation gap.
