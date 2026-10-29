# M3-W1-T1 — Backend and Database Foundation Testing

Tested on 2026-10-27 using Windows with Ubuntu 26.04 under WSL 2.

## Environment

- Python 3.11.15
- PostgreSQL 16.15
- pgvector 0.8.7
- FastAPI 0.115.12
- SQLAlchemy 2.0.41
- Alembic 1.16.1
- psycopg 3.2.9

## Results

- FastAPI started without GPU or model checkpoints.
- GET /health returned status ok, and /docs displayed OpenAPI documentation.
- The shared SQLAlchemy Base imported successfully.
- Python connected to the PostgreSQL development database.
- The initial Alembic revision upgraded a separate empty test database to head.
- Running upgrade head again succeeded.
- Alembic current displayed ad2dffcc02df as head.
- Alembic check reported no new upgrade operations.
- A migration attempt without pgvector reported the expected missing-extension error.
- Alembic metadata comparison detected a temporary model definition.
- The dedicated PostgreSQL test verified rollback after an exception.
- The final test suite passed: 13 passed, with one dependency deprecation warning.
- A clean Python 3.11 environment installed backend/requirements.txt and ran the
  non-database tests: 9 passed and 1 integration test skipped.

## Commands

From the repository root:

    python -m pytest backend/tests/test_foundation.py -v
    python -m alembic -c database/alembic.ini heads
    python -m alembic -c database/alembic.ini current
    python -m alembic -c database/alembic.ini check

The rollback test requires TEST_DATABASE_URL pointing to a dedicated PostgreSQL
test database. The commands above use the configured DATABASE_URL for Alembic.

## Notes and remaining integration

The warning concerns a deprecated AnyIO alias used by Starlette's test client.
No real LiveKit, vision worker or model-service integration was tested by this
foundation task. The metadata comparison checked Alembic detection directly;
future model registration and generated revisions must be reviewed with Member 2.

The extension must be provisioned before applying the initial revision. Keep
database credentials, private media and model weights out of Git.

## Additional verification

- A registered temporary model was detected by Alembic through the model
  registry and migration environment, using a temporary copy of the files.
- The 404 response follows the documented error envelope.
- The 405 response preserves its Allow header.
- Shared UUID and UTC timestamp mixins were verified with an ORM model.
