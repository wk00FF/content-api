"""add comment indexes

Revision ID: 164a177a34ad
Revises: 96c3f72a60ca
Create Date: 2026-12-31 00:27:22.041506

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '164a177a34ad'
down_revision: Union[str, Sequence[str], None] = '96c3f72a60ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index("ix_comments_article_id", "comments", ["article_id"])
    op.create_index("ix_comments_parent_id", "comments", ["parent_id"])
    op.create_index("ix_comments_root_id", "comments", ["root_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_comments_root_id", table_name="comments")
    op.drop_index("ix_comments_parent_id", table_name="comments")
    op.drop_index("ix_comments_article_id", table_name="comments")
