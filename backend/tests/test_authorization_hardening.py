"""Deterministic HTTP security checks with an empty fake DB (no integration claim)."""

import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.core.config import Settings, get_settings
from backend.app.core.security import create_access_token
from backend.app.main import app
from backend.app.models.identity import User
from backend.app.services.audio_storage import PrivateAudioStore
from database.session import get_session


OWNER = uuid.uuid4()
RESOURCE = uuid.uuid4()
SECRET = "automated-security-test-secret-at-least-32-characters"
ROUTES = [
    ("GET", f"/api/v1/sessions/{RESOURCE}"),
    ("GET", "/api/v1/sessions/current"),
    ("GET", f"/api/v1/sessions/{RESOURCE}/status"),
    ("POST", f"/api/v1/sessions/{RESOURCE}/viewer-token"),
    ("POST", f"/api/v1/sessions/{RESOURCE}/camera-token"),
    ("POST", f"/api/v1/sessions/{RESOURCE}/stop"),
    ("GET", f"/api/v1/frames?session_id={RESOURCE}"),
    ("GET", f"/api/v1/frames/{RESOURCE}"),
    ("GET", f"/api/v1/frames/{RESOURCE}/image"),
    ("GET", f"/api/v1/questions?session_id={RESOURCE}"),
    ("GET", f"/api/v1/questions/{RESOURCE}"),
    ("GET", f"/api/v1/questions/{RESOURCE}/audio"),
]


@pytest.fixture
def security_client(monkeypatch, tmp_path):
    monkeypatch.setenv("AUTH_JWT_SECRET", SECRET)
    monkeypatch.setenv("LIVEKIT_API_KEY", "synthetic-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", SECRET)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", '["https://frontend.example.test"]')
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    get_settings.cache_clear()

    class EmptyDB:
        def get(self, model, identity):
            if model is User and identity == OWNER:
                return User(id=OWNER, email="synthetic@example.invalid", password_hash="unused")

        def scalar(self, query):
            return None

    previous = dict(app.dependency_overrides)
    app.dependency_overrides[get_session] = lambda: EmptyDB()
    try:
        # No lifespan: these tests exercise HTTP security, not model startup.
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


@pytest.mark.parametrize("method,path", ROUTES)
@pytest.mark.parametrize("credential", ["missing", "invalid", "expired", "wrong-purpose"])
def test_all_private_routes_reject_bad_auth(security_client, method, path, credential):
    headers = {}
    if credential == "invalid":
        headers["Authorization"] = "Bearer not-a-jwt"
    elif credential != "missing":
        now = datetime.now(timezone.utc)
        token = jwt.encode({
            "sub": str(OWNER), "iat": now - timedelta(minutes=2),
            "exp": now - timedelta(seconds=1) if credential == "expired" else now + timedelta(minutes=2),
            "purpose": "pairing" if credential == "wrong-purpose" else "access",
        }, SECRET, algorithm="HS256")
        headers["Authorization"] = "Bearer " + token
    response = security_client.request(method, path, headers=headers)
    assert response.status_code == 401
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("method,path", ROUTES)
def test_unowned_or_missing_resources_are_hidden(security_client, method, path):
    response = security_client.request(method, path, headers={
        "Authorization": "Bearer " + create_access_token(OWNER),
    })
    assert response.status_code == 404
    assert str(RESOURCE) not in response.text


@pytest.mark.parametrize("origin,allowed", [
    ("https://frontend.example.test", True),
    ("https://frontend.example.test.evil.test", False),
    ("https://evil.test", False), ("null", False),
])
def test_cors_exact_origin_and_delete_preflight(security_client, origin, allowed):
    response = security_client.options(f"/api/v1/sessions/{RESOURCE}", headers={
        "Origin": origin, "Access-Control-Request-Method": "DELETE",
        "Access-Control-Request-Headers": "Authorization",
    })
    assert response.status_code == (200 if allowed else 400)
    assert response.headers.get("access-control-allow-origin") == (origin if allowed else None)
    assert "access-control-allow-credentials" not in response.headers


@pytest.mark.parametrize("origin", ["*", "null", "https://*.example.test", "https://x.test/",
                                        "https://user:pass@x.test", "https://x.test?token=secret"])
def test_cors_config_rejects_non_origins(origin):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="postgresql+psycopg://test:test@localhost/test",
                 cors_allowed_origins=[origin])


@pytest.mark.parametrize("key", ["../secret.wav", "..\\secret.wav", "/etc/passwd", "C:\\private.wav",
                                "a" * 32 + ".wav:stream", "a" * 32 + ".wav/extra"])
def test_private_audio_traversal_never_reads_or_deletes(tmp_path, key):
    store = PrivateAudioStore(tmp_path / "audio")
    outside = tmp_path / "secret.wav"
    outside.write_bytes(b"synthetic-private-bytes")
    for operation in (store.read, store.delete):
        with pytest.raises(ValueError):
            operation(key)
    assert outside.read_bytes() == b"synthetic-private-bytes"


def test_private_audio_rejects_symlink_and_fifo(tmp_path):
    store = PrivateAudioStore(tmp_path / "audio")
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"private")
    key = "a" * 32 + ".wav"
    try:
        (store.root / key).symlink_to(outside)
    except OSError:
        pytest.skip("Symlink privileges unavailable on this platform.")
    for operation in (store.read, store.delete):
        with pytest.raises(ValueError):
            operation(key)
    assert outside.read_bytes() == b"private"
    (store.root / key).unlink()
    if hasattr(os, "mkfifo"):
        os.mkfifo(store.root / key)
        with pytest.raises(ValueError):
            store.read_bounded(key, max_bytes=100)
