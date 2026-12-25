from __future__ import annotations

import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models import Article, Comment, User


class Like(Base):
    __tablename__ = "likes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=True
    )
    comment_id: Mapped[int | None] = mapped_column(
        ForeignKey("comments.id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "(article_id IS NOT NULL) <> (comment_id IS NOT NULL)",
            name="either_article_or_comment",
        ),
        UniqueConstraint("user_id", "article_id", name="uq_likes_user_article"),
        UniqueConstraint("user_id", "comment_id", name="uq_likes_user_comment"),
        Index("ix_likes_article_id", "article_id"),
        Index("ix_likes_comment_id", "comment_id"),
    )

    user: Mapped[User] = relationship(back_populates="likes")
    article: Mapped[Article | None] = relationship(back_populates="likes")
    comment: Mapped[Comment | None] = relationship(back_populates="likes")