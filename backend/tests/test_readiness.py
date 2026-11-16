"""/health/ready and AI readiness report what really works."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.core import readiness


def fake_app(**state):
    return SimpleNamespace(state=SimpleNamespace(**state))


SETTINGS = SimpleNamespace(livekit_url="ws://127.0.0.1:1", model_service_url="http://127.0.0.1:1",
                           question_vlm_model="qwen2.5vl:3b", question_model_directory=None)


def test_ai_is_starting_while_models_warm_up(monkeypatch):
    from backend.app.ai import question_pipeline as qp

    monkeypatch.setattr(qp, "_model_service_state", lambda app, settings: "ready")
    assert qp.ai_service_state(fake_app(question_pipeline_status="starting"), SETTINGS) == "starting"
    assert qp.ai_service_state(fake_app(question_pipeline_status="ready"), SETTINGS) == "ready"
    monkeypatch.setattr(qp, "_model_service_state", lambda app, settings: "unavailable")
    assert qp.ai_service_state(fake_app(question_pipeline_status="starting"), SETTINGS) == "unavailable"
    assert qp.ai_service_state(fake_app(question_pipeline_status="stopped"), SETTINGS) == "unavailable"


def test_ready_report_names_each_missing_component(monkeypatch):
    from backend.app.ai import question_pipeline as qp

    monkeypatch.setattr(readiness, "database_reachable", lambda: True)
    monkeypatch.setattr(readiness, "tcp_reachable", lambda url, timeout=0.5: True)
    monkeypatch.setattr(readiness, "speech_worker_running", lambda: False)
    monkeypatch.setattr(qp, "ai_service_state", lambda app, settings: "degraded")
    coordinator = SimpleNamespace(describe=lambda: {"active_sessions": 0, "spare_worker": "running"})
    app = fake_app(question_pipeline_status="ready", question_models_warm=True,
                   worker_coordinator=coordinator)
    report = readiness.readiness_report(app, SETTINGS)
    assert report["status"] == "not_ready"
    assert report["components"]["speech_to_text"]["state"] == "unavailable"
    assert report["components"]["answer_models"]["state"] == "degraded"
    assert report["components"]["vision"]["state"] == "ready"


def test_ready_report_all_green(monkeypatch):
    from backend.app.ai import question_pipeline as qp

    monkeypatch.setattr(readiness, "database_reachable", lambda: True)
    monkeypatch.setattr(readiness, "tcp_reachable", lambda url, timeout=0.5: True)
    monkeypatch.setattr(readiness, "speech_worker_running", lambda: True)
    monkeypatch.setattr(qp, "ai_service_state", lambda app, settings: "ready")
    coordinator = SimpleNamespace(describe=lambda: {"active_sessions": 1, "spare_worker": "absent"})
    app = fake_app(question_pipeline_status="ready", question_models_warm=True,
                   worker_coordinator=coordinator)
    assert readiness.readiness_report(app, SETTINGS)["status"] == "ready"


def test_ready_endpoint_returns_503_until_everything_works(monkeypatch):
    from backend.app.main import app

    monkeypatch.setattr("backend.app.core.readiness.readiness_report",
                        lambda app, settings: {"status": "not_ready", "components": {}})
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/health/ready")
        assert response.status_code == 503 and response.json()["status"] == "not_ready"
