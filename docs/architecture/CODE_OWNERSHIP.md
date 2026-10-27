# VISIONASSIST — Code Ownership and Repository Structure

**Status:** Provisional shared implementation agreement  
**Applies to:** All three members and all five sprints  
**Primary development branch:** `develop`

## 1. Purpose

Define a single repository structure, explicit module ownership and safe integration rules for the VISIONASSIST project.

The purpose is to prevent duplicate implementations, conflicting database migrations, overlapping file modifications and incompatible interfaces.

This document complements the API, database and streaming contracts in `docs/contracts/`.

## 2. Authoritative Repository Layout

```text
VISIONASSIST/
├── mobile/
├── dashboard/
├── infra/
│   └── livekit/
├── vision/
│   ├── ingestion/
│   ├── selection/
│   ├── enhancement/
│   ├── ocr/
│   ├── detection/
│   ├── embeddings/
│   ├── retrieval/
│   ├── storage/
│   └── tests/
├── backend/
│   └── app/
│       ├── api/
│       ├── auth/
│       ├── sessions/
│       ├── speech/
│       ├── ai/
│       └── services/
├── database/
│   ├── base.py
│   ├── session.py
│   └── migrations/
├── docs/
│   ├── architecture/
│   ├── contracts/
│   ├── vision/
│   └── testing/
├── tests/
├── README.md
└── CONTRIBUTING.md
```

The listed directories are the intended structure. They will be populated during implementation and need not contain placeholder files solely to appear in Git.

## 3. Member 1 — Mobile, Dashboard and Streaming

Primary ownership:

- `mobile/`
- `dashboard/`
- `infra/livekit/`
- Mobile/dashboard-specific tests and documentation

Responsibilities:

- Flutter Android application.
- Camera capture and LiveKit publication.
- React dashboard and LiveKit subscription.
- Mobile audio recording and spoken answer playback.
- Accessible English/French interface.
- Session interaction, status and Q&A presentation.
- LiveKit infrastructure configuration and connectivity tests.

Member 1 does not create public backend endpoints, generate LiveKit signing credentials or access PostgreSQL directly from Flutter/React.

## 4. Member 2 — Vision, Multimedia Storage and Retrieval

Primary ownership:

- `vision/`
- `vision/tests/`
- `docs/vision/`
- Vision-specific testing and evaluation assets

Responsibilities:

- Python LiveKit subscriber.
- Frame ingestion and bounded buffers.
- Sharpness, novelty and informative-frame selection.
- Optional image enhancement.
- PaddleOCR English/French recognition.
- YOLOX object detection.
- Embedding generation.
- Protected selected-image storage.
- Multimedia repository implementations.
- Temporal, keyword, object, semantic and hybrid retrieval.
- Vision-worker recovery.
- Visual retention and cleanup.

Member 2 owns the multimedia ORM models and proposes visual-table migrations.

Member 2 does not create a second public FastAPI service or an independent Alembic environment.

## 5. Member 3 — Backend, AI and Shared Database Infrastructure

Primary ownership:

- `backend/app/`
- Backend-specific tests and documentation
- `database/base.py`
- `database/session.py`
- Shared Alembic configuration and migration integration

Responsibilities:

- FastAPI application.
- Authentication and session authorization.
- User and session lifecycle.
- LiveKit publisher/viewer/worker token generation.
- Trusted worker startup and stop coordination.
- Public frames, questions, sessions and status APIs.
- Speech-to-text.
- Evidence retrieval orchestration.
- Vision-language model integration.
- Short grounded answers and uncertainty handling.
- Text-to-speech.
- English/French answer pipeline.
- Question/answer/evidence persistence.
- Application-layer deletion coordination.

Member 3 does not duplicate Member 2's frame processing, OCR, object detection or retrieval algorithms.

## 6. Shared Database Rules

There is exactly one PostgreSQL database and one coordinated Alembic migration chain.

### Member 3 owns

- Shared SQLAlchemy base and metadata registration.
- Connection configuration and database-session factory.
- Alembic environment and migration sequencing.
- Users, sessions, questions, answers and question-evidence models.
- Integration of multimedia migrations into the shared history.

### Member 2 owns

- Visual-frame, OCR, object and vision-processing models.
- Visual embedding fields and indexes.
- Multimedia repository implementation.
- Protected image storage implementation.
- Visual retention and deletion operations.
- Multimedia migration proposals.

### Migration coordination

- The initial users/sessions migration must precede visual foreign keys referencing sessions.
- The visual-frames migration must precede question-evidence foreign keys referencing frames.
- Only one migration chain is used.
- Conflicting migration heads must not be merged.
- Both Members 2 and 3 review changes affecting shared database relationships.
- No member creates a separate database connection configuration that bypasses the approved shared configuration.

The definitive SQL schema follows `docs/contracts/DATABASE_CONTRACT.md`.

## 7. Legacy Scaffolding

Existing scaffold directories such as:

- `backend/app/vision/`
- `backend/app/retrieval/`
- `backend/app/db/`

must not become competing implementations.

If retained, they may contain lightweight integration adapters, imports or compatibility wrappers approved by the relevant owners.

Actual frame processing and multimedia retrieval implementations belong under root-level `vision/`.

Actual shared SQLAlchemy metadata and Alembic configuration belong under root-level `database/`.

Before replacing or removing any legacy scaffold files, verify whether they contain real code and coordinate the change through a pull request.

Do not silently duplicate their contents.

## 8. Shared Interfaces

All integrations must follow:

- `docs/contracts/API_CONTRACT.md`
- `docs/contracts/DATABASE_CONTRACT.md`
- `docs/contracts/STREAMING_CONTRACT.md`

Conventions:

- UUID identifiers.
- UTC timestamps.
- `snake_case` JSON fields.
- `en` and `fr` language codes.
- One public FastAPI backend.
- Authorized and session-scoped retrieval.
- Protected media access.
- No independently invented shared API shapes.

## 9. Dependency and Import Boundaries

The Flutter and React applications communicate with FastAPI and LiveKit through authorized interfaces.

The Python vision worker subscribes to LiveKit and persists visual evidence through the shared database layer.

The FastAPI application accesses multimedia retrieval through Member 2's agreed Python interfaces.

Avoid importing heavyweight OCR, detection or streaming-worker runtimes merely to start FastAPI or load lightweight retrieval functions.

The backend and vision worker may be separate processes using the same Python version and shared database contracts.

Do not create circular dependencies between `backend/`, `vision/` and `database/`.

## 10. Branch and Pull Request Rules

- `main` is reserved for approved stable releases.
- `develop` is the team integration branch.
- Every issue is implemented in a dedicated branch based on current `develop`.
- Feature branches target `develop` through pull requests.
- Avoid direct commits to `main` or `develop`.
- One owner implements each issue.
- Cross-owner changes must be coordinated.
- Shared API or database contract changes require corresponding documentation and test updates.
- Each PR references its GitHub issue.

## 11. Shared File Ownership

The following require coordinated review:

- Root `README.md`.
- `CONTRIBUTING.md`.
- `docs/contracts/`.
- `docs/architecture/`.
- Shared `database/` configuration.
- Alembic migrations.
- Deployment configuration spanning multiple components.
- Root integration tests.
- Final release and presentation documentation.

Task-specific ownership does not grant permission to overwrite another member's work.

## 12. Testing Responsibilities

Each member writes unit and component tests for their own implementation.

Integration tests are jointly owned, with a named lead assigned to each test scenario.

Tests must cover:

- Real phone-camera streaming.
- Concurrent dashboard and vision subscriptions.
- Correct session identifiers.
- Multimedia persistence and retrieval.
- English and French visual Q&A.
- Evidence-grounded answers.
- Worker recovery and session cleanup.
- Authorized media access.
- No cross-session data leakage.
- Final application performance and usability.

A component is not marked complete solely because isolated unit tests pass when its acceptance criteria require end-to-end integration.

## 13. Definition of Done

Before an issue is marked Done:

1. The implementation follows the approved ownership boundary.
2. Relevant contracts match the code.
3. Required tests pass.
4. No duplicate subsystem is introduced.
5. Shared migrations remain consistent.
6. No secrets or private media are committed.
7. Documentation is updated when necessary.
8. The PR is reviewed and merged into `develop`.

## 14. Change Control

If implementation requires a different structure or ownership assignment:

1. Identify affected modules.
2. Explain why the proposed change is necessary.
3. Update the relevant contracts and task descriptions.
4. Obtain affected owners' review.
5. Merge the change through the approved workflow.

No member may independently redefine shared architecture during implementation.
