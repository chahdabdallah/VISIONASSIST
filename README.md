# VISIONASSIST

AI-powered visual assistant for blind and visually impaired users. University multimedia database and image processing project, Fall 2026–2027.

## Required functionality
- Phone camera live video streaming (WebRTC via self-hosted LiveKit).
- Select useful, sharp, novel, informative frames; OCR and object detection.
- Store images and time/object/text metadata and search by time and meaning.
- Spoken questions and evidence-grounded, spoken answers in English and French.
- Accessible Flutter mobile application and React dashboard with live stream, status, timeline and Q&A history.
- Privacy: no face recognition; delete old media; consent-based testing. Never make safety guarantees or guess when evidence is weak.

## Team Responsibilities and Code Ownership

VISIONASSIST is developed by three members, each leading a distinct subsystem while participating in shared integration and testing.

| Member | Primary Responsibility | Owned Directories |
|---|---|---|
| Member 1 | Flutter Android application, React dashboard, LiveKit streaming infrastructure, accessibility and user experience | `mobile/`, `dashboard/`, `infra/livekit/` |
| Member 2 | Python vision worker, frame selection, PaddleOCR, YOLOX, image enhancement, multimedia storage, embeddings and hybrid retrieval | `vision/`, `docs/vision/` |
| Member 3 | FastAPI backend, authentication, session/token management, shared database infrastructure, speech recognition, visual question answering and text-to-speech | `backend/app/`, shared database configuration and migration integration |

### Shared Database Ownership

The project uses one PostgreSQL database and one coordinated Alembic migration history.

- Member 3 owns `database/base.py`, `database/session.py`, the Alembic environment and migration integration.
- Member 2 owns multimedia models, visual-table migration contributions and visual data repositories.
- Changes affecting shared database relationships require coordination between Members 2 and 3.
- No member creates an independent database schema, Alembic environment or competing implementation.

For the definitive repository structure and file ownership rules, see [Code Ownership and Repository Structure](docs/architecture/CODE_OWNERSHIP.md).

## Workflow
- `main`: stable demonstration release; `develop`: shared integration.
- Use `feature/<task-id>-<slug>` created from fresh `develop`.
- All task work enters `develop` by reviewed PR; update `main` only after end-to-end testing.
- Link each PR to its GitHub issue. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Project stage
Repository foundation only. Dependencies, runtime services and model weights are installed and benchmarked in Week 1 tasks; no untested model version or machine capability is assumed.

## Key documents

- [Architecture overview](docs/architecture/overview.md)
- [Shared API and integration contract](docs/contracts/API_CONTRACT.md)
- [Shared database and migration contract](docs/contracts/DATABASE_CONTRACT.md)
- [LiveKit streaming and session lifecycle contract](docs/contracts/STREAMING_CONTRACT.md)
- [Collaboration rules](CONTRIBUTING.md)
- [Environment template](.env.example)
- [Code ownership and repository structure](docs/architecture/CODE_OWNERSHIP.md)
- [Integration decisions and implementation gates](docs/architecture/INTEGRATION_DECISIONS.md)

The three shared contracts above are the authoritative technical specifications for cross-member integration. Any proposed change to their interfaces, ownership or lifecycle rules must be coordinated through a pull request targeting `develop`.

These contracts define the planned architecture. Functionality is considered implemented only after its code and required tests are completed.

## Getting started
Clone repository and checkout `develop`. Follow module README files as features are implemented. Never commit `.env`, recorded audio, private media, or model weights.
