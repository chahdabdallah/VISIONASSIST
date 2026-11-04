"""Identity and session models shared through the project database."""

import uuid
from enum import Enum
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, UUIDPrimaryKeyMixin, UTCTimestampMixin


class SessionState(str, Enum):
    CREATED = "created"
    ACTIVE = "active"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


class User(UUIDPrimaryKeyMixin, UTCTimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)


class Session(UUIDPrimaryKeyMixin, UTCTimestampMixin, Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('created', 'active', 'stopping', 'stopped', 'failed')",
            name="valid_session_status",
        ),
        CheckConstraint(
            "language IN ('en', 'fr')",
            name="valid_session_language",
        ),
        UniqueConstraint("id", "user_id", name="uq_sessions_id_user_id"),
    )

    language: Mapped[str] = mapped_column(
        String(2),
        nullable=False,
        default="en",
        server_default="en",
    )
    stop_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    worker_cleanup_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    room_cleanup_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SessionState.CREATED.value,
    )
    room_name: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )


def room_name_for_session(session_id: uuid.UUID) -> str:
    return f"visionassist_{session_id}"
