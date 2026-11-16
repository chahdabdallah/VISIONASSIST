"""A spare vision worker loads the models before the first session."""
import time
import uuid
from types import SimpleNamespace

from backend.app.services import worker_coordinator as wc
from backend.app.services.worker_protocol import WorkerReply


class FakePipe:
    def __init__(self, launched):
        self.alive = True
        self.process = SimpleNamespace(poll=lambda: None if self.alive else 0)
        self.requests = []
        launched.append(self)

    def request(self, command):
        self.requests.append(command)
        if command.action == "stop":
            self.alive = False
            return WorkerReply(request_id=command.request_id, session_id=command.session_id,
                               state="stopped", cleanup_complete=True)
        return WorkerReply(request_id=command.request_id, session_id=command.session_id,
                           state="ready")

    def close(self):
        self.alive = False


class FakeClaim:
    def __init__(self, path):
        pass

    def close(self):
        pass


def wait_for(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


def start_command(session_id):
    from datetime import datetime, timedelta, timezone

    from backend.app.services.worker_protocol import WorkerStartCommand
    from backend.tests.test_worker_transport import TOKEN

    return WorkerStartCommand(
        session_id=session_id,
        room_name=f"visionassist_{session_id}",
        participant_identity=f"vision_{session_id}",
        livekit_url="ws://localhost:7880",
        access_token=TOKEN,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )


def test_spare_is_used_by_first_session_and_relaunched_after_stop(monkeypatch, tmp_path):
    monkeypatch.setattr(wc, "SessionClaim", FakeClaim)
    monkeypatch.setattr(wc.WorkerCoordinator, "SPARE_RELAUNCH_DELAY_SECONDS", 0.01)
    launched = []
    coordinator = wc.WorkerCoordinator(lambda: FakePipe(launched), lock_directory=tmp_path,
                                       keep_spare=True)
    try:
        assert wait_for(lambda: len(launched) == 1)          # spare before any session
        spare = launched[0]
        session = uuid.uuid4()
        assert coordinator.start(start_command(session)).state == "ready"
        assert len(launched) == 1 and spare.requests          # the spare took the session
        time.sleep(0.05)
        assert len(launched) == 1                             # no second model set meanwhile
        coordinator.stop(session)
        assert wait_for(lambda: len(launched) == 2)           # ready for the next session
        assert launched[1].alive
    finally:
        coordinator.shutdown()
    assert not launched[1].alive


def test_dead_spare_is_replaced_by_a_fresh_worker(monkeypatch, tmp_path):
    monkeypatch.setattr(wc, "SessionClaim", FakeClaim)
    launched = []
    coordinator = wc.WorkerCoordinator(lambda: FakePipe(launched), lock_directory=tmp_path,
                                       keep_spare=True)
    try:
        assert wait_for(lambda: len(launched) == 1)
        launched[0].alive = False
        coordinator.start(start_command(uuid.uuid4()))
        assert len(launched) == 2 and launched[1].requests
    finally:
        coordinator.shutdown()


def test_no_spare_by_default(monkeypatch, tmp_path):
    launched = []
    coordinator = wc.WorkerCoordinator(lambda: FakePipe(launched), lock_directory=tmp_path)
    time.sleep(0.05)
    assert launched == []
    coordinator.shutdown()


def test_prewarm_gives_the_analyser_the_settings_it_requires(monkeypatch):
    """The spare worker has no session yet; the analysis process must still
    be able to read VisionSettings (it crashed with VISION_DATABASE_URL)."""
    from backend.app.services import vision_worker_adapter as adapter
    from vision.analysis import analyzer_process
    from vision.config.settings import VisionSettings

    for name in ("VISION_DATABASE_URL", "VISION_LIVEKIT_URL", "VISION_WORKER_IDENTITY",
                 "VISION_PREWARM_ANALYZER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:5433/visionassist")
    monkeypatch.setenv("LIVEKIT_URL", "ws://192.168.1.101:7880")
    monkeypatch.setenv("VISION_OCR_ENABLED", "true")
    calls = []
    monkeypatch.setattr(analyzer_process, "prewarm", lambda: calls.append(True))
    adapter._prewarm_analysis()
    assert calls == [True]
    settings = VisionSettings.from_env()          # what the analysis process runs
    assert settings.livekit_url.startswith("ws://")
