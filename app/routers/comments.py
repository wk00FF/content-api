from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Article, Comment, User
from app.schemas.comment import CommentCreate, CommentResponse
from app.schemas.pagination import Page

router = APIRouter(prefix="/comments", tags=["Comments"])


@router.post("/", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
async def create_comment(
    comment_in: CommentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CommentResponse:
    article = await db.get(Article, comment_in.article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")

    comment = Comment(
        text=comment_in.text,
        article_id=comment_in.article_id,
        user_id=current_user.id,
    )

    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return CommentResponse.model_validate(comment)


@router.get("/", response_model=Page[CommentResponse])
async def list_comments(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    article_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> Page[CommentResponse]:
    stmt = select(Comment)
    if article_id is not None:
        stmt = stmt.where(Comment.article_id == article_id)

    count_stmt = select(func.count()).select_from(Comment)
    if article_id is not None:
        count_stmt = count_stmt.where(Comment.article_id == article_id)

    count_result = await db.execute(count_stmt)
    total = count_result.scalar_one()

    result = await db.execute(stmt.limit(limit).offset(offset))
    comments = result.scalars().all()
    return Page[CommentResponse](
        items=[CommentResponse.model_validate(c) for c in comments],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{comment_id}", response_model=CommentResponse)
async def get_comment(
    comment_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CommentResponse:
    comment = await db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    return CommentResponse.model_validate(comment)


@router.put("/{comment_id}", response_model=CommentResponse)
async def update_comment(
    comment_id: int,
    comment_in: CommentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CommentResponse:
    comment = await db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found")

    if comment.user_id != current_user.id and not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    comment.text = comment_in.text
    comment.article_id = comment_in.article_id

    await db.commit()
    await db.refresh(comment)
    return CommentResponse.model_validate(comment)


@router.delete("/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_comment(
    comment_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    comment = await db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found")

    if comment.user_id != current_user.id and not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    await db.delete(comment)
    await db.commit()