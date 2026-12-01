"""Refresh scoped credentials only for database-authorized live sessions."""

import logging

from sqlalchemy import select, text

from backend.app.models.identity import Session
from backend.app.services.worker_protocol import WorkerStartCommand


logger = logging.getLogger(__name__)


class SessionCredentialRenewalBatch:
    def __init__(self, factory, coordinator, issue, livekit_url):
        self.factory = factory
        self.coordinator = coordinator
        self.issue = issue
        self.livekit_url = livekit_url

    def __call__(self):
        for session_id in self.coordinator.renewal_candidates(limit=4):
            try:
                with self.factory() as db:
                    db.execute(text("SET LOCAL lock_timeout = '1s'"))
                    db.execute(text("SET LOCAL statement_timeout = '5s'"))
                    session = db.scalar(
                        select(Session)
                        .where(Session.id == session_id)
                        .with_for_update(skip_locked=True)
                        .execution_options(populate_existing=True)
                    )
                    if (
                        session is None
                        or session.status not in {"created", "active"}
                        or session.stop_requested_at is not None
                    ):
                        continue

                    credential = self.issue(session.id, "vision")
                    command = WorkerStartCommand(
                        session_id=session.id,
                        room_name=session.room_name,
                        participant_identity=credential.participant_identity,
                        livekit_url=self.livekit_url,
                        access_token=credential.access_token,
                        expires_at=credential.expires_at,
                    )
                    self.coordinator.refresh(command)
                    db.commit()
            except Exception:
                logger.warning("Worker credential renewal requires retry.")
from contextlib import asynccontextmanager


@asynccontextmanager
async def worker_credential_renewal(app):
    import asyncio
    from sqlalchemy.orm import sessionmaker

    from backend.app.core.config import get_settings
    from backend.app.services.cleanup_retry import CleanupRetryLoop
    from backend.app.services.livekit_tokens import issue_room_credential
    from database.session import get_engine

    settings = get_settings()
    coordinator = getattr(app.state, "worker_coordinator", None)
    app.state.worker_renewal_loop = None

    if (
        not settings.worker_credential_renewal_enabled
        or coordinator is None
        or settings.livekit_api_key is None
        or settings.livekit_api_secret is None
        or not settings.livekit_api_key.get_secret_value().strip()
        or not settings.livekit_api_secret.get_secret_value().strip()
    ):
        yield
        return

    def issue(session_id, role):
        return issue_room_credential(
            session_id,
            role,
            api_key=settings.livekit_api_key.get_secret_value(),
            api_secret=settings.livekit_api_secret.get_secret_value(),
            ttl_seconds=settings.livekit_token_ttl_seconds,
        )

    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    batch = SessionCredentialRenewalBatch(
        factory, coordinator, issue, settings.livekit_url,
    )
    loop = CleanupRetryLoop(batch, interval_seconds=5)
    loop.start()
    app.state.worker_renewal_loop = loop
    try:
        yield
    finally:
        await asyncio.to_thread(loop.stop)
        app.state.worker_renewal_loop = None
