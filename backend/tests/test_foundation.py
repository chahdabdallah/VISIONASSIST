from fastapi.testclient import TestClient

from backend.app.main import app
from database.base import Base


def test_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_openapi_contains_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/health" in response.json()["paths"]


def test_shared_base_has_metadata():
    assert Base.metadata is not None

def test_missing_database_url_fails_clearly(monkeypatch):
    from database.session import get_engine
    import pytest

    get_engine.cache_clear()
    monkeypatch.delenv("DATABASE_URL", raising=False)

    try:
        with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
            get_engine()
    finally:
        get_engine.cache_clear()


def test_invalid_database_url_fails_clearly(monkeypatch):
    from database.session import get_engine
    import pytest

    get_engine.cache_clear()
    monkeypatch.setenv("DATABASE_URL", "sqlite:///not-postgresql.db")

    try:
        with pytest.raises(ValueError, match="postgresql\\+psycopg"):
            get_engine()
    finally:
        get_engine.cache_clear()

def test_database_session_rolls_back_on_error(monkeypatch):
    import pytest
    from sqlalchemy import text
    from sqlalchemy.orm import sessionmaker

    import database.session as db

    import os

    test_database_url = os.getenv("TEST_DATABASE_URL")
    if not test_database_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")

    db.get_engine.cache_clear()
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    engine = db.get_engine()

    with engine.connect() as connection:
        connection.execute(text(
            "CREATE TEMPORARY TABLE rollback_test (value integer)"
        ))
        connection.commit()

        # Keep the test session on this connection so the temporary table
        # remains available for verification.
        monkeypatch.setattr(
            db,
            "sessionmaker",
            lambda **kwargs: sessionmaker(
                bind=connection,
                expire_on_commit=False,
            ),
        )

        session_generator = db.get_session()
        session = next(session_generator)

        session.execute(text(
            "INSERT INTO rollback_test (value) VALUES (1)"
        ))

        with pytest.raises(RuntimeError, match="test failure"):
            session_generator.throw(RuntimeError("test failure"))

        count = connection.execute(
            text("SELECT COUNT(*) FROM rollback_test")
        ).scalar_one()

        assert count == 0

def test_api_import_does_not_load_vision_or_livekit():
    import subprocess
    import sys

    script = """
import sys
import backend.app.main

blocked = ("paddleocr", "yolox", "livekit")
loaded = [
    name for name in sys.modules
    if name.split(".")[0].lower() in blocked
]
if loaded:
    raise SystemExit("Unexpected heavy imports: " + ", ".join(loaded))
"""

    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr

def test_settings_reject_missing_database_url(monkeypatch):
    import pytest
    from pydantic import ValidationError

    from backend.app.core.config import Settings

    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_reject_invalid_livekit_url():
    import pytest
    from pydantic import ValidationError

    from backend.app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://test:test@localhost/test_db",
            livekit_url="https://localhost:7880",
        )


def test_settings_reject_invalid_model_service_url():
    import pytest
    from pydantic import ValidationError

    from backend.app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://test:test@localhost/test_db",
            model_service_url="ftp://localhost/model",
        )

def test_missing_route_uses_error_envelope():
    from uuid import UUID

    with TestClient(app) as client:
        response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["message"]
    UUID(error["request_id"])

def test_method_not_allowed_preserves_allow_header():
    with TestClient(app) as client:
        response = client.post("/health")

    assert response.status_code == 405
    assert "GET" in response.headers["allow"]
    assert response.json()["error"]["code"] == "HTTP_ERROR"

def test_shared_mixins_define_uuid_and_utc_columns():
    from datetime import timedelta

    from sqlalchemy.orm import DeclarativeBase

    from database.base import UUIDPrimaryKeyMixin, UTCTimestampMixin, utc_now

    class TestBase(DeclarativeBase):
        pass

    class ExampleModel(UUIDPrimaryKeyMixin, UTCTimestampMixin, TestBase):
        __tablename__ = "example_model"

    assert ExampleModel.__table__.primary_key.columns.keys() == ["id"]
    assert ExampleModel.__table__.c.created_at.type.timezone is True
    assert ExampleModel.__table__.c.updated_at.type.timezone is True
    assert utc_now().utcoffset() == timedelta(0)
