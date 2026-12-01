"""Verify the real worker command respects a PostgreSQL queue lock."""

import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import text

from test_auth_api import auth_client
from test_question_upload_api import upload_setup


def test_second_worker_cannot_take_queue_lock(upload_setup):
    client, db, store = upload_setup
    engine = db.get_bind().engine
    with engine.connect().execution_options(
        isolation_level="AUTOCOMMIT",
    ) as connection:
        assert connection.scalar(text(
            "SELECT pg_try_advisory_lock(1129468756, 47)"
        ))
        try:
            environment = os.environ.copy()
            environment["DATABASE_URL"] = engine.url.render_as_string(
                hide_password=False,
            )
            result = subprocess.run(
                [
                    sys.executable, "-m", "backend.app.speech.worker",
                    "--model-dir", str(Path("unused-test-model")),
                    "--once",
                ],
                env=environment,
                capture_output=True,
                text=True,
                timeout=20,
            )
            assert result.returncode == 2, "Worker lock check failed."
            assert "Another speech worker" in result.stdout
        finally:
            connection.execute(text(
                "SELECT pg_advisory_unlock(1129468756, 47)"
            ))
