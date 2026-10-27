# VISIONASSIST

AI-powered visual assistant for blind and visually impaired users. University multimedia database and image processing project, Fall 2026–2027.

## Required functionality
- Phone camera live video streaming (WebRTC via self-hosted LiveKit).
- Select useful, sharp, novel, informative frames; OCR and object detection.
- Store images and time/object/text metadata and search by time and meaning.
- Spoken questions and evidence-grounded, spoken answers in English and French.
- Accessible Flutter mobile application and React dashboard with live stream, status, timeline and Q&A history.
- Privacy: no face recognition; delete old media; consent-based testing. Never make safety guarantees or guess when evidence is weak.

## Architecture and ownership
- Member 1: `mobile/`, `dashboard/`, client LiveKit publishing/viewing.
- Member 2: `backend/app/vision/`, `retrieval/`, `db/` and vision worker.
- Member 3: `backend/app/api/`, `assistant/`, `schemas/`, API/session coordination.
- Shared: `infra/`, `docs/`, CI, integration and presentation.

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

The three shared contracts above are the authoritative technical specifications for cross-member integration. Any proposed change to their interfaces, ownership or lifecycle rules must be coordinated through a pull request targeting `develop`.

These contracts define the planned architecture. Functionality is considered implemented only after its code and required tests are completed.

## Getting started
Clone repository and checkout `develop`. Follow module README files as features are implemented. Never commit `.env`, recorded audio, private media, or model weights.
