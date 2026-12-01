# Architecture (initial design)

1. Flutter publishes live phone camera via LiveKit (WebRTC). The phone separately submits audio questions to the FastAPI HTTP API.
2. React subscribes to the same authorized LiveKit room for live video and calls FastAPI for status/history.
3. A Python vision worker subscribes to the phone track, decodes samples, keeps a recent-frame buffer, selects useful frames, runs OCR/detection, creates descriptions/embeddings, and persists selected evidence.
4. PostgreSQL + pgvector stores metadata, timestamps, retrieval vectors and Q&A evidence links. Media files are stored in configured non-Git storage.
5. FastAPI manages sessions and short-lived media credentials; transcription and assistant services retrieve evidence and run a vision-language model, returning short grounded answers with English/French speech audio.
6. Distinguish *current-view* questions (recent frame buffer, freshness check) from *historical-memory* questions (stored temporal/semantic retrieval).
7. No face recognition, unsupported safety promises, or silent guesses. Delete expired records and files; consent-based testing only.

## Open decisions resolved during Week 1
- Final compatible model weights, languages, licensing, hardware and runtime latency.
- Exact server/client SDK versions and deployment network/TURN/TLS requirements.
- Quality thresholds, embedding dimension, frame sample rates and retention settings.
- Final request/response contract versions after all three members approve.

## Implementation decisions and ownership

Use the [code ownership specification](CODE_OWNERSHIP.md) and [integration decisions](INTEGRATION_DECISIONS.md) alongside the authoritative API, database and streaming contracts. In particular, Member 3 owns the shared Alembic integration; Member 2 owns multimedia models and approved visual migration contributions. The repository is a scaffold until Sprint 1 implementations are tested.
