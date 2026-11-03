import pytest

from backend.app.core.config import get_settings


@pytest.fixture(autouse=True)
def isolate_application_settings(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://test:test@localhost:5432/test_db",
    )
    monkeypatch.setenv("LIVEKIT_URL", "ws://localhost:7880")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


import pytest


@pytest.fixture(autouse=True)
def isolate_question_maintenance(monkeypatch):
    from backend.app.core.config import get_settings

    monkeypatch.setenv("QUESTION_MAINTENANCE_ENABLED", "false")
    monkeypatch.setenv("WORKER_CREDENTIAL_RENEWAL_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
