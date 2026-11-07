"""Member 2 multimedia ORM models; uses Member 3's shared declarative Base.

Do not import this module from real-time ingestion: it requires SQLAlchemy/pgvector.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, JSON,
    String, Text, Uuid, desc, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, utc_now


class VisualFrame(Base):
    __tablename__ = "visual_frames"
    __table_args__ = (
        CheckConstraint("width > 0", name="positive_width"),
        CheckConstraint("height > 0", name="positive_height"),
        CheckConstraint("processing_status IN ('pending', 'processing', 'completed', 'failed')", name="valid_processing_status"),
        CheckConstraint("sharpness_score IS NULL OR sharpness_score >= 0", name="valid_sharpness_score"),
        CheckConstraint("novelty_score IS NULL OR novelty_score >= 0", name="valid_novelty_score"),
        CheckConstraint("information_score IS NULL OR information_score >= 0", name="valid_information_score"),
        Index("ix_visual_frames_session_captured_frame", "session_id", desc("captured_at"), desc("frame_id")),
    )

    frame_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sharpness_score: Mapped[float | None] = mapped_column(Float)
    novelty_score: Mapped[float | None] = mapped_column(Float)
    information_score: Mapped[float | None] = mapped_column(Float)
    phash: Mapped[str | None] = mapped_column(String(64))
    processing_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    # The Sprint 3 multilingual model is pinned to a 384-dimensional vector
    # space. Both identity and revision are stored to prevent cross-model
    # comparisons after a controlled rebuild.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(384))
    embedding_model: Mapped[str | None] = mapped_column(String(160))
    embedding_model_revision: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    ocr_regions: Mapped[list[FrameOCR]] = relationship(back_populates="frame", passive_deletes=True)
    objects: Mapped[list[FrameObject]] = relationship(back_populates="frame", passive_deletes=True)


class FrameOCR(Base):
    __tablename__ = "frame_ocr"
    __table_args__ = (CheckConstraint("confidence >= 0 AND confidence <= 1", name="valid_confidence"),
        Index("ix_frame_ocr_normalized_text_prefix", "normalized_text",
              postgresql_ops={"normalized_text": "text_pattern_ops"}),)

    ocr_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    frame_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("visual_frames.frame_id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bounding_box: Mapped[list[float]] = mapped_column(JSON, nullable=False)

    frame: Mapped[VisualFrame] = relationship(back_populates="ocr_regions")


class FrameObject(Base):
    __tablename__ = "frame_objects"
    __table_args__ = (CheckConstraint("confidence >= 0 AND confidence <= 1", name="valid_confidence"),)

    detection_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    frame_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("visual_frames.frame_id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bounding_box: Mapped[list[float]] = mapped_column(JSON, nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)

    frame: Mapped[VisualFrame] = relationship(back_populates="objects")


class VisionProcessingEvent(Base):
    __tablename__ = "vision_processing_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('started', 'completed', 'failed', 'warning', 'info')", name="valid_event_type"),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    frame_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("visual_frames.frame_id", ondelete="SET NULL"), index=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
