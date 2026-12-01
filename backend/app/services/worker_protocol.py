"""Private worker-control proposal; not a public API or approved M2 interface."""

import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    model_validator,
)

from backend.app.models.identity import room_name_for_session


class WorkerStartCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["start"] = "start"
    request_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    session_id: uuid.UUID
    room_name: str
    participant_identity: str
    livekit_url: str
    access_token: SecretStr
    expires_at: datetime

    @model_validator(mode="after")
    def validate_scope(self):
        if self.room_name != room_name_for_session(self.session_id):
            raise ValueError("Worker room does not match session.")
        if self.participant_identity != f"vision_{self.session_id}":
            raise ValueError("Worker identity does not match session.")
        if self.expires_at.utcoffset() is None:
            raise ValueError("Credential expiry must include a timezone.")
        if self.expires_at <= datetime.now(timezone.utc):
            raise ValueError("Worker credential has expired.")
        if not self.access_token.get_secret_value():
            raise ValueError("Worker credential is required.")
        return self

    def to_private_wire(self) -> str:
        """Only for the trusted child pipe. Never log this result."""
        payload = self.model_dump(mode="json")
        payload["access_token"] = self.access_token.get_secret_value()
        import json
        return json.dumps(payload)


class WorkerControlCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["stop", "status"]
    request_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    session_id: uuid.UUID


class WorkerReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: uuid.UUID
    session_id: uuid.UUID
    state: Literal[
        "starting", "ready", "processing", "degraded",
        "unavailable", "stopped", "error",
    ]
    cleanup_complete: bool = False
    camera_frame_received: bool = False
    camera_publisher_identity: str | None = None

    last_received_at: datetime | None = None
    last_processed_at: datetime | None = None
    # Frames with OCR/detection results (not merely saved to disk).
    processed_frame_count: int = Field(default=0, ge=0)
    saved_frame_count: int = Field(default=0, ge=0)
    analysis_state: Literal[
        "ready", "loading", "restarting", "unavailable", "in_process",
    ] | None = None
    queue_depth: int = Field(default=0, ge=0)
