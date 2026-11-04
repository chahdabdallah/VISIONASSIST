"""merge multimedia and question migration heads

Revision ID: 60e3dd029055
Revises: b19f0a7c41e2, ce88dbb2d698
Create Date: 2026-11-03 16:08:36.767469

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '60e3dd029055'
down_revision: Union[str, None] = ('b19f0a7c41e2', 'ce88dbb2d698')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
