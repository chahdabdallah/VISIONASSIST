# Sprint 1 PostgreSQL verification

Date: 2026-11-05. Scope: the dedicated local visionassist_test database,
repository migrations, and backend/vision regression tests. Real phone and
LiveKit media acceptance remain separate.

## Connection and schema

- Local connection: 127.0.0.1, port 5433; database visionassist_test.
- PostgreSQL 16.14; pgvector extension 0.8.7.
- Existing database revision: ab6c052e1c47.
- Repository has one migration head: ab6c052e1c47.
- Alembic comparison: no new upgrade operations detected.
- Ten public tables include users/sessions, visual metadata and question/evidence.
- No migration was needed or applied to visionassist_test.

The corrected connection is stored only in the Git-ignored project .env as
TEST_DATABASE_URL. No password or complete connection string is recorded here.

## Fresh migration verification

A uniquely named temporary database was created on the same local PostgreSQL
server. pgvector was provisioned there, then Alembic verified:

| Check | Result |
| --- | --- |
| Empty database upgrade to head | Passed |
| Repeated upgrade to head | Passed |
| ORM versus fresh schema comparison | No new upgrade operations |
| Downgrade to base | Passed |
| Re-upgrade to head | Passed |
| ORM comparison after re-upgrade | No new upgrade operations |
| Remove temporary verification database | Completed |

Migration connections were disposed before removing the temporary database.
The existing test database was not downgraded, recreated or schema-migrated.

## Test results

The first combined run reported 489 passed and 5 failed, with no skips. The
failures were legacy auth/session tests that still assumed the retired API
router. Their media/coordinator fixture now configures credentials before
TestClient caches settings and explicitly supplies deterministic private
adapters. Authorization and publisher/viewer grant assertions remain enforced.
The unavailable-camera assertion matches the canonical boolean status schema.

The targeted auth/session rerun passed all 58 tests. This includes persisted
French session language, scoped tokens, wrong-user rejection, lifecycle status
and cleanup behavior against actual PostgreSQL.

Final combined regression result: **494 passed, 0 failed, 0 skipped**, in
128.93 seconds. This supersedes the earlier database-skipped local run.

One existing Starlette/AnyIO deprecation warning is unrelated to these changes.
Media service adapters are simulated in API tests; a passing PostgreSQL suite
is not evidence of physical camera streaming or LiveKit-room deletion.

## Reproduction

From the repository root, the test modules load the private project .env.
Use the existing vision environment for the private adapter subprocess tests:

```powershell
$env:WORKER_TEST_PYTHON = (Resolve-Path '.venv_issue17_check/Scripts/python.exe').Path
.venv/Scripts/python.exe -m pytest backend/tests vision/tests -q --tb=short
```

For migrations, point DATABASE_URL privately at the intended isolated
verification database, then run Alembic with database/alembic.ini. Use a new
empty database for downgrade/fresh-install checks and provision pgvector first.
Remove only the database created for that run. Never downgrade an existing
database containing valuable data.

## Remaining Sprint 1 acceptance

Docker Compose LiveKit verification, simultaneous Android/React/Python video,
physical shutdown/reconnect checks, complete runtime resource measurements,
remaining artifact licensing and cross-member approvals remain open.