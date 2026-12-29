"""add cover_url to articles

Revision ID: 96c3f72a60ca
Revises: 8b8f3e185034
Create Date: 2026-12-29 22:40:53.227429

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '96c3f72a60ca'
down_revision: Union[str, Sequence[str], None] = '8b8f3e185034'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('articles', sa.Column('cover_url', sa.String(512), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('articles', 'cover_url')
