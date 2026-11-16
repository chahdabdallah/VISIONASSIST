"""Session-scoped runtime observations, supplied by trusted adapters."""

import uuid
from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field


HealthState = Literal[
    "starting", "ready", "connected", "processing", "disconnected",
    "degraded", "unavailable", "stopped", "error",
]


class StreamStatus(BaseModel):
    state: HealthState = "unavailable"
    camera_publishing: bool = False


class WorkerStatus(BaseModel):
    state: HealthState = "unavailable"
    last_received_at: datetime | None = None
    last_processed_at: datetime | None = None
    processed_frame_count: int = Field(default=0, ge=0)
    saved_frame_count: int = Field(default=0, ge=0)
    analysis_state: str | None = None
    queue_depth: int = Field(default=0, ge=0)


class AIStatus(BaseModel):
    state: HealthState = "unavailable"


class RuntimeObservation(BaseModel):
    session_id: uuid.UUID
    room_name: str
    stream: StreamStatus = Field(default_factory=StreamStatus)
    vision_worker: WorkerStatus = Field(default_factory=WorkerStatus)
    ai_service: AIStatus = Field(default_factory=AIStatus)
    # True only after a trusted adapter verifies usable camera video.
    usable_camera_video: bool = False


class RuntimeObserver(Protocol):
    def observe(
        self, session_id: uuid.UUID, room_name: str,
    ) -> RuntimeObservation:
        ...


class UnconfiguredObserver:
    def observe(
        self, session_id: uuid.UUID, room_name: str,
    ) -> RuntimeObservation:
        return RuntimeObservation(session_id=session_id, room_name=room_name)


class CoordinatorObserver:
    def __init__(
        self, coordinator, room_admin=None, freshness_seconds=3,
        ai_service_state="unavailable",
    ):
        self.coordinator = coordinator
        self.room_admin = room_admin
        self.freshness_seconds = freshness_seconds
        self.ai_service_state = ai_service_state

    def observe(self, session_id, room_name):
        from datetime import datetime, timezone

        stream = StreamStatus()
        worker = WorkerStatus()
        reply = None

        if self.room_admin is not None:
            try:
                stream = self.room_admin.camera_publication(
                    session_id, room_name,
                )
            except Exception:
                stream = StreamStatus()

        if self.coordinator is not None:
            try:
                candidate = self.coordinator.status(session_id)
                if candidate.session_id != session_id:
                    raise ValueError("Worker observation scope mismatch.")
                reply = candidate
                worker = WorkerStatus(
                    state=reply.state,
                    last_received_at=reply.last_received_at,
                    last_processed_at=reply.last_processed_at,
                    processed_frame_count=reply.processed_frame_count,
                    saved_frame_count=reply.saved_frame_count,
                    analysis_state=reply.analysis_state,
                    queue_depth=reply.queue_depth,
                )
            except Exception:
                worker = WorkerStatus()

        fresh_frame = False
        if (
            reply is not None
            and reply.camera_frame_received
            and reply.camera_publisher_identity == f"camera_{session_id}"
            and reply.last_received_at is not None
            and reply.last_received_at.utcoffset() is not None
            # Usable video is about the camera: frames keep arriving even
            # while the analysis models load or restart.
            and reply.state in {"ready", "processing", "degraded"}
        ):
            age = (
                datetime.now(timezone.utc) - reply.last_received_at
            ).total_seconds()
            fresh_frame = 0 <= age <= self.freshness_seconds

        return RuntimeObservation(
            session_id=session_id,
            room_name=room_name,
            stream=stream,
            vision_worker=worker,
            ai_service=AIStatus(state=self.ai_service_state),
            usable_camera_video=(
                stream.state == "connected"
                and stream.camera_publishing
                and fresh_frame
            ),
        )


from fastapi import Request


def get_runtime_observer(request: Request) -> RuntimeObserver:
    # Local import avoids a cycle with the room adapter's status models.
    from backend.app.services.livekit_admin import get_room_admin
    from backend.app.core.config import get_settings
    from backend.app.ai.question_pipeline import ai_service_state

    coordinator = getattr(request.app.state, "worker_coordinator", None)
    room_admin = get_room_admin()
    if coordinator is None and room_admin is None:
        return UnconfiguredObserver()

    return CoordinatorObserver(
        coordinator,
        room_admin,
        freshness_seconds=get_settings().camera_frame_freshness_seconds,
        ai_service_state=ai_service_state(request.app, get_settings()),
    )
