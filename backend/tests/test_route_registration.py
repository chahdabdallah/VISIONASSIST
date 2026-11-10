"""Verify the public application, rather than isolated routers."""

from collections import Counter

from fastapi.routing import APIRoute

from backend.app.main import app


def test_public_routes_have_unique_methods_and_paths():
    counts = Counter(
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    )
    assert {key: count for key, count in counts.items() if count > 1} == {}


def test_session_routes_use_the_coordinated_implementation():
    expected = {
        ("POST", "/api/v1/sessions"),
        ("POST", "/api/v1/sessions/{session_id}/viewer-token"),
        ("POST", "/api/v1/sessions/{session_id}/stop"),
        ("GET", "/api/v1/sessions/{session_id}/status"),
    }
    actual = {
        (method, route.path): route.endpoint.__module__
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    for key in expected:
        assert actual[key] == "backend.app.api.sessions"
    assert ("POST", "/api/v1/sessions/{session_id}/worker/start") not in actual
