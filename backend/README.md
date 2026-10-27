# FastAPI backend — Member 3

This folder is the **single public HTTP API** and AI orchestration service for VISIONASSIST.

Member 3 owns application authentication, users and sessions, LiveKit token issuance, authorized session/worker lifecycle coordination, speech-to-text, retrieval orchestration, vision-language answering, text-to-speech and public frame/question/media routes.

**Do not implement vision processing or multimedia persistence here a second time.** Member 2 implements ingestion, OCR, detection, storage repositories, embeddings and hybrid retrieval under the root-level `vision/` package. Shared SQLAlchemy metadata, database sessions and the single Alembic migration history belong under root-level `database/`, coordinated by Member 3. The backend may import lightweight, documented interfaces supplied by Member 2, but should not load camera/OCR/detection worker runtimes merely to start the API.

The current backend folders are scaffolding only; they do not yet constitute a working FastAPI application. Member 3's Sprint 1 issues must create reproducible dependencies, configuration and startup/testing instructions.

See [code ownership](../docs/architecture/CODE_OWNERSHIP.md), [API contract](../docs/contracts/API_CONTRACT.md), [database contract](../docs/contracts/DATABASE_CONTRACT.md), and [streaming contract](../docs/contracts/STREAMING_CONTRACT.md).
