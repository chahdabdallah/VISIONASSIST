# M2-W1-T3 — Multimedia storage verification evidence

## Environment
- Python: 3.11.9 (reported by developer)
- SQLAlchemy: 2.1.6; pgvector Python: 0.5.1; psycopg: 3.3.6; Alembic: 1.20.1 (reported by developer)
- PostgreSQL server version: **NOT YET VERIFIED**
- pgvector server extension version: **NOT YET VERIFIED**
- Shared Member 3 ORM registration: **PASSED** (`users`, `sessions`, 4 multimedia tables registered)
- Shared session foreign key: **PASSED** (`sessions.id`)
- Image storage unit tests: **7 PASSED**
- Existing vision regression tests: **95 PASSED** before final package
- Alembic revision: `b19f0a7c41e2`, parent `86de4c3f924b`; **migration execution pending**

## Schema
`users -> sessions -> visual_frames -> {frame_ocr, frame_objects}`.
`vision_processing_events` references `sessions`; optional frame FK uses SET NULL.

## Postgres integration results
- Migration upgrade: PENDING
- Migration downgrade/re-upgrade on **disposable** database: PENDING
- pgvector extension: PENDING
- Frame insert/read and session isolation: PENDING
- UTC time range and cursor pagination: PENDING
- OCR/detection persistence: PENDING
- File compensation and deletions: PENDING
- Index catalog inspection: PENDING

## Security
- No application credentials committed.
- UUID relative image keys; configure a **private** directory outside web roots.
- Backend must authorize session ID before calling repository.
- Real images and tokens must never be included in this report.

## Open approvals and limitations
- Member 3: approve migration chain, session FK, ORM import registration and transaction coordination.
- Member 1: confirm bounding-box convention for saved JPEG dimensions.
- Team: approve embedding model and dimension before semantic search indexing.
- Database/filesystem dual-write is compensated on synchronous failure, but sudden power loss can leave orphan images; periodic reconciliation is needed.
