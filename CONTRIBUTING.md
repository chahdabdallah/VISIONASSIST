# Development Rules

1. One owner per issue. Review across owners for shared APIs, database migrations or streaming changes.
2. Branch off latest `develop`: `git switch develop && git pull && git switch -c feature/m2-w2-t3-ocr-persistence`.
3. Do not push directly to `main` or `develop`. Open a PR targeting `develop`.
4. Issue must state objective, scope, dependencies, expected files, acceptance tests and evidence.
5. PR must link issue, describe changes, list tests run, identify API/database/config impacts, and obtain a teammate review. On free private repositories this may be a team rule rather than an enforced GitHub rule.
6. API schemas and shared migration integration are maintained by Member 3; Member 2 contributes multimedia models and visual-table migrations; LiveKit infrastructure and clients are maintained by Member 1. A cross-boundary edit needs approval from affected owner(s).
7. Do not create duplicate STT, frame retrieval, or persistence implementations in different modules.
8. Keep secrets only in ignored local `.env` files. Commit `.env.example` with placeholders. Do not add private camera recordings, identifiable people, model weights, database dumps, or tokens.
9. Every PR must pass relevant unit/contract/integration tests. A task is Done only once merged, verified, and documented.
10. Agree on revisions to interfaces through a PR updating the contract documents first (or together with code), including migration impact.

## Code Ownership and Shared Database Rules

All contributors must follow [Code Ownership and Repository Structure](docs/architecture/CODE_OWNERSHIP.md).

### Member Responsibilities

- **Member 1:** Owns `mobile/`, `dashboard/` and `infra/livekit/`.
- **Member 2:** Owns `vision/`, vision processing, multimedia repositories, retrieval implementation and multimedia ORM models.
- **Member 3:** Owns `backend/app/`, FastAPI endpoints, authentication, AI orchestration and shared database infrastructure.

### Database and Migration Coordination

- The repository has one shared PostgreSQL database.
- Member 3 maintains the shared SQLAlchemy base, database-session configuration and Alembic environment under `database/`.
- Member 2 contributes visual-table models and approved multimedia migrations.
- All migrations belong to one coordinated Alembic history.
- Member 3 coordinates migration ordering and integration.
- Member 2 and Member 3 must coordinate changes involving multimedia foreign keys or shared tables.
- Session tables must exist before visual-frame foreign keys reference them.
- Visual-frame tables must exist before question-evidence foreign keys reference them.
- No duplicate database initialization, migration environment or conflicting migration heads are permitted.

### Cross-Member Changes

A member may modify another member's owned files only when the change is coordinated and reviewed.

Changes to `README.md`, `CONTRIBUTING.md`, `docs/contracts/`, shared database configuration or cross-member infrastructure require review from affected owners.

All implementations must conform to the approved API, database and streaming contracts.

### Pull Request Requirements

Each pull request must:

1. Target `develop`.
2. Reference its corresponding GitHub issue.
3. Respect module ownership.
4. Include relevant testing evidence.
5. Update documentation when shared behavior changes.
6. Avoid adding credentials, private media or model weights.
7. Preserve the single shared migration history.

## Branches and release
`main` is demo-ready; `develop` is the shared integration branch. Releases merge tested `develop` into `main` after full demo regression and are tagged.
