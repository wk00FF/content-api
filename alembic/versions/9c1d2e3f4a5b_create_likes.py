"""create likes

Revision ID: 9c1d2e3f4a5b
Revises: 572613ffbe71
Create Date: 2026-12-25 06:14:42.697000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '9c1d2e3f4a5b'
down_revision: str | Sequence[str] | None = '572613ffbe71'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'likes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('article_id', sa.Integer(), nullable=True),
        sa.Column('comment_id', sa.Integer(), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint(
            '(article_id IS NOT NULL) <> (comment_id IS NOT NULL)',
            name='ck_likes_either_article_or_comment',
        ),
        sa.UniqueConstraint('user_id', 'article_id', name='uq_likes_user_article'),
        sa.UniqueConstraint('user_id', 'comment_id', name='uq_likes_user_comment'),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'], name='fk_likes_user_id_users', ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['article_id'], ['articles.id'], name='fk_likes_article_id_articles', ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['comment_id'], ['comments.id'], name='fk_likes_comment_id_comments', ondelete='CASCADE'
        ),
    )
    op.create_index('ix_likes_article_id', 'likes', ['article_id'])
    op.create_index('ix_likes_comment_id', 'likes', ['comment_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_likes_comment_id', table_name='likes')
    op.drop_index('ix_likes_article_id', table_name='likes')
    op.drop_table('likes')