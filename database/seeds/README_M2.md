# Task 19 deterministic synthetic test records

The opt-in `vision/tests/test_multimedia_postgres.py` test creates synthetic users,
active sessions, a JPEG frame, OCR region and object detection, then cleans them up.
It requires `TEST_DATABASE_URL` containing `test` in the **database name** and
refuses to run against a normal database. This is preferable to a global seed
that might populate a production database. Do not execute against a shared DB.

Use the migration and verification instructions in `TASK19_APPLY.md`.
