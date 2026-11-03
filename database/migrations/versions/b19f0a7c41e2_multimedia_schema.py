"""Member 2 multimedia schema; must follow Member 3 users/sessions revision.

Revision ID: b19f0a7c41e2
Revises: 86de4c3f924b
"""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = 'b19f0a7c41e2'
down_revision = '86de4c3f924b'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')
    op.create_table('visual_frames',
        sa.Column('frame_id', sa.Uuid(), primary_key=True),
        sa.Column('session_id', sa.Uuid(), sa.ForeignKey('sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('processed_at', sa.DateTime(timezone=True)),
        sa.Column('image_path', sa.String(512), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('sharpness_score', sa.Float()),
        sa.Column('novelty_score', sa.Float()),
        sa.Column('information_score', sa.Float()),
        sa.Column('phash', sa.String(64)),
        sa.Column('processing_status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('embedding', Vector()),
        sa.Column('embedding_model', sa.String(160)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('width > 0', name='ck_visual_frames_positive_width'),
        sa.CheckConstraint('height > 0', name='ck_visual_frames_positive_height'),
        sa.CheckConstraint("processing_status IN ('pending','processing','completed','failed')", name='ck_visual_frames_valid_processing_status'),
        sa.CheckConstraint('sharpness_score IS NULL OR sharpness_score >= 0', name='ck_visual_frames_valid_sharpness_score'),
        sa.CheckConstraint('novelty_score IS NULL OR novelty_score >= 0', name='ck_visual_frames_valid_novelty_score'),
        sa.CheckConstraint('information_score IS NULL OR information_score >= 0', name='ck_visual_frames_valid_information_score'),
    )
    op.create_index('ix_visual_frames_session_id', 'visual_frames', ['session_id'])
    op.execute('CREATE INDEX ix_visual_frames_session_captured_frame ON visual_frames (session_id, captured_at DESC, frame_id DESC)')

    op.create_table('frame_ocr',
        sa.Column('ocr_id', sa.Uuid(), primary_key=True),
        sa.Column('frame_id', sa.Uuid(), sa.ForeignKey('visual_frames.frame_id', ondelete='CASCADE'), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('normalized_text', sa.Text(), nullable=False),
        sa.Column('language', sa.String(16)),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('bounding_box', sa.JSON(), nullable=False),
        sa.CheckConstraint('confidence >= 0 AND confidence <= 1', name='ck_frame_ocr_valid_confidence'),
    )
    op.create_index('ix_frame_ocr_frame_id', 'frame_ocr', ['frame_id'])
    # Portable B-tree prefix/keyword lookup; FTS/trigram is reserved for retrieval sprint.
    op.create_index('ix_frame_ocr_normalized_text_prefix', 'frame_ocr', ['normalized_text'], postgresql_ops={'normalized_text': 'text_pattern_ops'})

    op.create_table('frame_objects',
        sa.Column('detection_id', sa.Uuid(), primary_key=True),
        sa.Column('frame_id', sa.Uuid(), sa.ForeignKey('visual_frames.frame_id', ondelete='CASCADE'), nullable=False),
        sa.Column('label', sa.String(160), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('bounding_box', sa.JSON(), nullable=False),
        sa.Column('model_name', sa.String(160), nullable=False),
        sa.CheckConstraint('confidence >= 0 AND confidence <= 1', name='ck_frame_objects_valid_confidence'),
    )
    op.create_index('ix_frame_objects_frame_id', 'frame_objects', ['frame_id'])
    op.create_index('ix_frame_objects_label', 'frame_objects', ['label'])

    op.create_table('vision_processing_events',
        sa.Column('event_id', sa.Uuid(), primary_key=True),
        sa.Column('session_id', sa.Uuid(), sa.ForeignKey('sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('frame_id', sa.Uuid(), sa.ForeignKey('visual_frames.frame_id', ondelete='SET NULL')),
        sa.Column('event_type', sa.String(32), nullable=False),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.CheckConstraint("event_type IN ('started','completed','failed','warning','info')", name='ck_vision_processing_events_valid_event_type'),
    )
    op.create_index('ix_vision_processing_events_session_id', 'vision_processing_events', ['session_id'])
    op.create_index('ix_vision_processing_events_frame_id', 'vision_processing_events', ['frame_id'])


def downgrade():
    op.drop_table('vision_processing_events')
    op.drop_table('frame_objects')
    op.drop_table('frame_ocr')
    op.drop_table('visual_frames')
    # Do not remove pgvector: other services may depend on this extension.
