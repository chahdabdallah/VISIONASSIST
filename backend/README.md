# VISIONASSIST FastAPI backend

Member 3 owns the public FastAPI application and coordinates the shared
database foundation. Member 2 owns visual processing and multimedia models.

## Requirements

- Python 3.11
- PostgreSQL 16 with the pgvector extension
- A local `.env` file containing `DATABASE_URL`
- `uv` for the installation commands below

## Install and start

Run from the repository root:

```powershell
uv venv --python 3.11 .venv
.venv\Scripts\Activate.ps1
uv pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --reload
```

Open `http://127.0.0.1:8000/health` for the health response and
`http://127.0.0.1:8000/docs` for OpenAPI documentation.

The health endpoint confirms that the API process responds; it does not
verify database, LiveKit or model-service availability.

## Configuration

Create a private `.env` file in the repository root. Never commit credentials.

```dotenv
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/visionassist
LIVEKIT_URL=ws://localhost:7880
# MODEL_SERVICE_URL=http://localhost:PORT
```

Replace the placeholders locally. URL-encode special characters in credentials.
`DATABASE_URL` is required. `MODEL_SERVICE_URL` is optional until a model
service is selected. Startup validates URL formats but does not connect to
LiveKit or a model service.

## Database and migrations

Provision PostgreSQL 16 and install pgvector. A database administrator must
enable the extension in each database before running the initial revision:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

From the repository root:

```powershell
python -m alembic -c database/alembic.ini upgrade head
python -m alembic -c database/alembic.ini current
python -m alembic -c database/alembic.ini heads
python -m alembic -c database/alembic.ini check
```

There is one shared declarative base, `database.base.Base`, and one Alembic
history under `database/migrations/`. Member 2 imports that base for multimedia
models. Register approved ORM model imports in `database/models.py` before
autogenerating revisions. Member 2 contributes visual-model revisions and
Member 3 coordinates revision ordering and integration. Review generated
migrations before applying them; do not create a separate migration history.

Database sessions require an explicit commit for successful writes and roll
back on exceptions. IDs are full UUIDs; timestamps must be timezone-aware UTC.
Coordinate enum values, uniqueness constraints and shared foreign keys with
the affected owner before adding models.

## Tests

```powershell
python -m pytest backend/tests -v
```

The PostgreSQL rollback integration test requires `TEST_DATABASE_URL` pointing
to a dedicated test database; otherwise it is skipped. Do not point tests
at a database containing valuable data.

For private adapter subprocess checks, set WORKER_TEST_PYTHON to an existing
Python environment containing the worker dependencies. The default is the
historical LOCALAPPDATA/VISIONASSIST/worker-venv location; the override avoids
requiring a duplicate environment installation.

## Current Sprint 1 functionality

The backend currently implements:

- FastAPI startup, health checks and OpenAPI documentation.
- Shared PostgreSQL, SQLAlchemy and Alembic infrastructure.
- User and session ORM models.
- Argon2 password hashing and JWT authentication.
- POST /api/v1/auth/login.
- Owner-protected GET /api/v1/sessions/{session_id}.
- Development-only demo-user and scoped LiveKit token helpers.

Member 2's vision worker and multimedia persistence use the shared
database foundation.

The public API also includes authenticated session creation, viewer credentials,
observed component status, and coordinated session termination. The single
implementation is `backend/app/api/sessions.py`. Legacy development routers
are not mounted; there is no separate public `/worker/start` step.

### Run the coordinated vision worker

Use the existing environment containing `backend/requirements-worker.txt`
dependencies. From the repository root, set the adapter command before starting
FastAPI (the absolute interpreter path avoids shell and PATH ambiguity):

```powershell
$workerPython = (Resolve-Path '.venv/Scripts/python.exe').Path
$env:WORKER_COMMAND = ConvertTo-Json -Compress -InputObject @($workerPython, '-m', 'backend.app.services.vision_worker_adapter')
.venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Configure `AUTH_JWT_SECRET`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`,
`LIVEKIT_API_SECRET` and `DATABASE_URL` privately. Use one backend process and
omit `--reload` for streaming verification. Without `WORKER_COMMAND`, health and
authentication remain available, but session creation returns 503 rather than
claiming that a worker started. Worker launch or protocol failures fail creation.
LiveKit connection proceeds asynchronously; use session status to detect
connection failure. A successful create response does not prove video reception.

`POST /api/v1/sessions` persists the selected language, dispatches the worker,
and returns a camera-only publisher token. Give that token to the phone;
React obtains its own subscribe-only token using the authenticated viewer API.
The backend observes fresh camera reception before marking a session active.
Stopping blocks new credentials and requests both worker and LiveKit-room
cleanup. The initial response may be `stopping`; poll status until `stopped`.
Missing cleanup acknowledgments must never be treated as successful teardown.

Older local LAN launchers may still call the retired `/worker/start`
route. Configure `WORKER_COMMAND` in its backend process and remove that
separate request when adapting the launcher. Do not start a second coordinator.

Implementation and unit tests do not establish physical-device acceptance.
The current checklist and remaining live checks are recorded in
`docs/testing/sprint1-completion-checklist.md`. Voice-question ingestion exists,
but the complete public AI-answering pipeline remains later-sprint work.

## Shared ORM mixins

Models may import `UUIDPrimaryKeyMixin` and `UTCTimestampMixin` from
`database.base` when those fields fit the approved schema. These mixins provide
a UUID primary key and timezone-aware timestamp defaults. Coordinate model
fields and migration changes with the relevant owner before use.
