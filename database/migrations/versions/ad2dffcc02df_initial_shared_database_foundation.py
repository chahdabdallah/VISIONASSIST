"""Initial shared database foundation.

Revision ID: ad2dffcc02df
Revises:
"""

from alembic import op


revision = "ad2dffcc02df"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # pgvector must be provisioned by a database administrator first.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_extension WHERE extname = 'vector'
            ) THEN
                RAISE EXCEPTION
                    'pgvector extension is missing. Provision it before running migrations.';
            END IF;
        END
        $$;
    """)


def downgrade() -> None:
    # The extension is separately provisioned and is not removed on downgrade.
    pass
