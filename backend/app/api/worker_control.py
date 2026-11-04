"""Owner-authorized local worker start. No public worker secrets."""
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from livekit import api
from sqlalchemy.orm import Session as DBSession

from backend.app.api.auth import current_user
from backend.app.api.session_lifecycle import owned_session, signing_credentials
from backend.app.core.config import get_settings
from backend.app.models.identity import User
from backend.app.services.worker_coordinator import WorkerBusy, coordinator
from database.session import get_session

router = APIRouter(tags=["Sessions"])


@router.post("/sessions/{session_id}/worker/start")
def start_worker(session_id: uuid.UUID, user: User = Depends(current_user), db: DBSession = Depends(get_session)):
    record = owned_session(db, session_id, user.id)
    if record.status not in ("created", "active"):
        raise HTTPException(status_code=409, detail="Session cannot start a worker")
    key, secret = signing_credentials()
    grant = api.VideoGrants(room_join=True, room=record.room_name,
                            can_publish=False, can_subscribe=True, can_publish_data=False)
    token = (api.AccessToken(key, secret)
             .with_identity(f"vision_{session_id}")
             .with_grants(grant).with_ttl(timedelta(minutes=15)).to_jwt())
    try:
        health = coordinator.start(session_id, token=token, server_url=get_settings().livekit_url)
    except WorkerBusy:
        raise HTTPException(status_code=409, detail="Worker already running") from None
    except (RuntimeError, TimeoutError):
        raise HTTPException(status_code=503, detail="Worker could not connect") from None
    if record.status == "created":
        record.status = "active"
        db.commit()
    return {"session_id": session_id, "vision_worker": health}
