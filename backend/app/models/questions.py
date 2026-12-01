"""Persisted question jobs and answers; private media keys are never public."""

import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    JSON,
    Float,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, UUIDPrimaryKeyMixin, UTCTimestampMixin, utc_now


class QuestionState(str, Enum):
    QUEUED = "queued"
    TRANSCRIBING = "transcribing"
    RETRIEVING = "retrieving"
    GENERATING = "generating"
    SYNTHESIZING = "synthesizing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


class Question(UUIDPrimaryKeyMixin, UTCTimestampMixin, Base):
    __tablename__ = "questions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["sessions.id", "sessions.user_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "user_id", "session_id", "client_request_id",
            name="uq_questions_owner_session_request",
        ),
        CheckConstraint(
            "status IN ('queued', 'transcribing', 'retrieving', 'generating', "
            "'synthesizing', 'completed', 'failed', 'canceled')",
            name="valid_question_status",
        ),
        CheckConstraint("language IN ('en', 'fr')", name="valid_question_language"),
        CheckConstraint("attempt_count >= 0", name="valid_question_attempts"),
        CheckConstraint(
            "input_byte_count > 0 AND input_duration_ms > 0 AND input_sample_rate > 0",
            name="valid_question_audio_metadata",
        ),
        CheckConstraint(
            "(lease_owner IS NULL) = (lease_expires_at IS NULL)",
            name="paired_question_lease",
        ),
        CheckConstraint(
            "status <> 'completed' OR completed_at IS NOT NULL",
            name="completed_question_timestamp",
        ),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    client_request_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="queued", server_default="queued",
        index=True,
    )
    state_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now,
    )
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcription_metadata: Mapped[dict | None] = mapped_column(
        JSON, nullable=True,
    )
    retrieval_metadata: Mapped[dict | None] = mapped_column(
        JSON, nullable=True,
    )

    input_audio_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    input_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    input_byte_count: Mapped[int] = mapped_column(Integer, nullable=False)
    input_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    input_sample_rate: Mapped[int] = mapped_column(Integer, nullable=False)
    input_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    input_deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True,
    )
    deadline_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0",
    )
    lease_owner: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Answer(UUIDPrimaryKeyMixin, UTCTimestampMixin, Base):
    __tablename__ = "answers"

    question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    uncertain: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
    )
    audio_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    audio_mime_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    audio_deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )


class QuestionEvidence(UUIDPrimaryKeyMixin, UTCTimestampMixin, Base):
    """Association to an actual stored visual frame."""

    __tablename__ = "question_evidence"
    __table_args__ = (
        UniqueConstraint(
            "question_id", "frame_id",
            name="uq_question_evidence_question_frame",
        ),
    )

    question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    frame_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visual_frames.frame_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    retrieval_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    image_sha256: Mapped[str | None] = mapped_column(
        String(64), nullable=True,
    )
