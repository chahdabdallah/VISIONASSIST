"""Verify the shared migration chain in an isolated temporary test schema."""

import os
import subprocess
import sys
import uuid

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main():
    load_dotenv(".env")
    configured = os.environ.get("TEST_DATABASE_URL") or os.environ.get(
        "DATABASE_URL"
    )
    if not configured:
        raise SystemExit("A private database URL is required.")

    url = make_url(configured).set(
        database="visionassist_migration_test"
    ).update_query_dict({"connect_timeout": "5"})
    schema = "question_verify_" + uuid.uuid4().hex
    engine = create_engine(url, hide_parameters=True)
    created = False

    try:
        with engine.begin() as connection:
            present = connection.scalar(text(
                "SELECT EXISTS ("
                "SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            ))
            if not present:
                raise SystemExit(
                    "Provision pgvector in the test database before retrying."
                )
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            connection.execute(text(
                f'CREATE TABLE "{schema}".alembic_version ('
                'version_num VARCHAR(32) NOT NULL PRIMARY KEY)'
            ))
            created = True

        isolated_url = url.update_query_dict({
            "options": f"-csearch_path={schema},public"
        })
        environment = os.environ.copy()
        environment["DATABASE_URL"] = isolated_url.render_as_string(
            hide_password=False
        )

        checks = [
            ("upgrade", "head"),
            ("check",),
            ("downgrade", "base"),
            ("upgrade", "head"),
            ("check",),
        ]
        for arguments in checks:
            result = subprocess.run(
                [
                    sys.executable, "-m", "alembic",
                    "-c", "database/alembic.ini", *arguments,
                ],
                env=environment,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.returncode:
                raise SystemExit(
                    "Migration verification failed at: "
                    + " ".join(arguments)
                    + ". Existing test tables were not changed."
                )
            print("PASS:", " ".join(arguments))

        print("PASS: empty-schema upgrade and downgrade/upgrade round trip.")
    finally:
        if created:
            with engine.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            print("Temporary verification schema removed.")
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Migration verification could not finish. "
            "Check test-database connectivity and schema permissions."
        ) from None
