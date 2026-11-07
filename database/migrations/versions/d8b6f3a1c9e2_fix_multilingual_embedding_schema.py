"""fix multilingual embedding schema and add cosine HNSW index.

Revision ID: d8b6f3a1c9e2
Revises: ab6c052e1c47
"""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision = "d8b6f3a1c9e2"
down_revision = "ab6c052e1c47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The original multimedia migration created the extension, but this keeps
    # this revision safe for a restored database missing the extension.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM visual_frames WHERE embedding IS NOT NULL) THEN
                RAISE EXCEPTION
                    'Cannot migrate visual_frames.embedding: legacy vectors need controlled regeneration';
            END IF;
        END $$;
    """)
    op.alter_column(
        "visual_frames",
        "embedding",
        existing_type=Vector(),
        type_=Vector(384),
        postgresql_using="embedding::vector(384)",
        existing_nullable=True,
    )
    op.add_column(
        "visual_frames",
        sa.Column("embedding_model_revision", sa.String(length=160), nullable=True),
    )
    op.create_check_constraint(
        "ck_visual_frames_embedding_metadata",
        "visual_frames",
        "embedding IS NULL OR (embedding_model IS NOT NULL AND embedding_model_revision IS NOT NULL)",
    )
    # Partial index keeps empty-evidence frames out and preserves an exact
    # sequential cosine query fallback for small collections.
    op.execute("""
        CREATE INDEX ix_visual_frames_embedding_hnsw
        ON visual_frames USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
        WHERE embedding IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_visual_frames_embedding_hnsw")
    op.drop_constraint("ck_visual_frames_embedding_metadata", "visual_frames")
    op.drop_column("visual_frames", "embedding_model_revision")
    op.alter_column(
        "visual_frames",
        "embedding",
        existing_type=Vector(384),
        type_=Vector(),
        postgresql_using="embedding::vector",
        existing_nullable=True,
    )
