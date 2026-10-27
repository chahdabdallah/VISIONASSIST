# M3-W1-T2 — Authentication and Session Bootstrap

Tested on 2026-10-27 using Python 3.11.15, PostgreSQL 16.15 and pgvector 0.8.7.

## Implemented

- Shared users and sessions ORM models and Alembic migration.
- UUID primary keys and a sessions.user_id foreign key to users.id.
- Timezone-aware creation and update timestamp columns.
- Session states: created, active, stopping, stopped and failed.
- Argon2 password hashing and verification.
- Signed access tokens with a 30-minute expiration.
- POST /api/v1/auth/login and owner-protected GET /api/v1/sessions/{session_id}.
- Development-only demo-user and LiveKit-token helpers.

## Database handoff

Member 2 can reference sessions.id from visual_frames.session_id.
The users/sessions migration follows revision ad2dffcc02df in the single
shared Alembic history. Coordinate visual migrations with Member 3.

Room names use visionassist_<full_session_uuid>. The camera identity is
camera_<full_session_uuid>; the worker identity is vision_<full_session_uuid>.

## Local results

- A fresh PostgreSQL database upgraded to revision 86de4c3f924b.
- Alembic check reported no unexpected operations.
- A foreign key to sessions.id was created in a test transaction and rolled back.
- The combined backend suite passed 31 tests with one dependency deprecation warning.
- Login, wrong-user rejection, invalid UUID, invalid token, expired token,
  password hashing and invalid session state were tested.
- The demo-user helper created a hashed password and correctly named room in
  the test database; its test records were removed.
- Camera and vision token claims were verified with fake credentials.

## Development token handoff

These helpers are for trusted local development only. APP_ENV must explicitly
be set to development. Configure AUTH_JWT_SECRET, LIVEKIT_API_KEY and
LIVEKIT_API_SECRET privately; never commit or send signing secrets.

After creating a demo user and session locally, an authorized developer can run:

    python -m backend.scripts.dev_livekit_token <session_uuid> camera
    python -m backend.scripts.dev_livekit_token <session_uuid> vision

Each command prints a bearer token that expires after 15 minutes. Treat tokens
as credentials and deliver them only to the authorized teammate through a
trusted channel. Do not include tokens in logs, commits, screenshots or issues.

The camera token is camera-publish-only. The vision token is subscribe-only.
The helper accepts only an existing session in created or active state.

## Pending integration

A real phone publisher and Python vision subscriber have not yet connected
using these tokens. This requires Member 1's LiveKit server and both teammates'
clients. Fake-token tests do not establish real streaming compatibility.

Task #41 must be reviewed and merged before this dependent work is merged.
This development authentication and bootstrap do not implement the full
Sprint 2 session lifecycle.

## Clean installation

A separate Python 3.11 virtual environment installed the pinned direct
dependencies successfully. Without TEST_DATABASE_URL, the suite reported
20 passed and 11 PostgreSQL integration tests skipped. The full run against
the dedicated test database reported 31 passed.

To create a local demo user and session, explicitly set APP_ENV=development
in the private environment, then run:

    python -m backend.scripts.create_demo_user

The script prompts for a password without displaying it. The local developer
must securely manage the resulting credentials and session ID.
