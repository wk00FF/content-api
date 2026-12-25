"""add comment nesting

Revision ID: a1b2c3d4e5f6
Revises: 9c1d2e3f4a5b
Create Date: 2026-12-25 11:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: str | Sequence[str] | None = '9c1d2e3f4a5b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'comments',
        sa.Column('parent_id', sa.Integer(), nullable=True),
    )
    op.add_column(
        'comments',
        sa.Column('root_id', sa.Integer(), nullable=True),
    )
    op.add_column(
        'comments',
        sa.Column('depth', sa.Integer(), nullable=False, server_default='0'),
    )
    op.add_column(
        'comments',
        sa.Column(
            'updated_at',
            sa.DateTime(),
            server_default=sa.text('now()'),
            nullable=False,
        ),
    )
    op.create_foreign_key(
        'fk_comments_parent_id_comments',
        'comments',
        'comments',
        ['parent_id'],
        ['id'],
        ondelete='CASCADE',
    )
    op.create_foreign_key(
        'fk_comments_root_id_comments',
        'comments',
        'comments',
        ['root_id'],
        ['id'],
        ondelete='CASCADE',
    )
    op.create_index('ix_comments_parent_id', 'comments', ['parent_id'])
    op.create_index('ix_comments_root_id', 'comments', ['root_id'])
    op.create_index('ix_comments_article_id', 'comments', ['article_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_comments_article_id', table_name='comments')
    op.drop_index('ix_comments_root_id', table_name='comments')
    op.drop_index('ix_comments_parent_id', table_name='comments')
    op.drop_constraint(
        'fk_comments_root_id_comments', 'comments', type_='foreignkey'
    )
    op.drop_constraint(
        'fk_comments_parent_id_comments', 'comments', type_='foreignkey'
    )
    op.drop_column('comments', 'updated_at')
    op.drop_column('comments', 'depth')
    op.drop_column('comments', 'root_id')
    op.drop_column('comments', 'parent_id')
