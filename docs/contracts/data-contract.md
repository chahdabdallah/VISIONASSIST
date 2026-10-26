# Multimedia and Retrieval Contracts — draft

Common fields: `session_id`, `frame_id`, `captured_at` (UTC ISO 8601), `image_ref` (authorized reference), `ocr_text`, `objects`, `description`, `quality`, `embedding_model_version`.

## Vision ingestion
`process_frame(session_id, frame_id, captured_at, image)` should provide retained/skipped status, reasons, frame references, and processing metrics. Agree on RGB/BGR frame format, dimensions and capture-time semantics during Week 1.

## Retrieval
`search_frames(session_id, question, time_range=None, top_k=5)` returns authorized ranked evidence with frame ID, capture timestamp, quality, OCR, detected objects and relevance signals. Member 3 interprets natural language into temporal constraints; Member 2 applies filters and ranking.

## Storage
PostgreSQL tables proposed: sessions, frames, ocr_results, detected_objects, questions, answer_evidence. Images live in a private mounted filesystem path, not in Git. pgvector embedding dimensions must match one selected versioned model. Expiry removes media and associated data; no cross-session search.

## Freshness
Current-view questions must access a sufficiently recent frame; historical questions search retained observations. Stale evidence must be labeled unavailable, not misreported as current.
