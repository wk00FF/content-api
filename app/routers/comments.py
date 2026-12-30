from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.cache import delete_cache, delete_pattern
from app.database import get_db
from app.dependencies import get_current_user, get_current_user_optional
from app.events import publish_event
from app.models import Article, Comment, Like, User
from app.schemas.comment import CommentCreate, CommentResponse, ReplyCreate
from app.schemas.like import LikeResponse
from app.schemas.pagination import Page

router = APIRouter(prefix="/comments", tags=["Comments"])


async def _apply_like_counts(
    comment: Comment,
    current_user_id: int | None,
    db: AsyncSession,
) -> None:
    comment.likes_count = len(comment.likes)
    if current_user_id is None:
        comment.is_liked = False
        return

    liked = await db.scalar(
        select(Like.id).where(
            Like.user_id == current_user_id,
            Like.comment_id == comment.id,
        )
    )
    comment.is_liked = liked is not None


async def _apply_like_counts_many(
    comments: list[Comment],
    current_user_id: int | None,
    db: AsyncSession,
) -> None:
    for comment in comments:
        comment.likes_count = len(comment.likes)

    if current_user_id is None or not comments:
        for comment in comments:
            comment.is_liked = False
        return

    liked_ids = set(
        (
            await db.scalars(
                select(Like.comment_id).where(
                    Like.user_id == current_user_id,
                    Like.comment_id.in_([comment.id for comment in comments]),
                )
            )
        ).all()
    )
    for comment in comments:
        comment.is_liked = comment.id in liked_ids


async def _get_comment_with_likes(comment_id: int, db: AsyncSession) -> Comment:
    comment = await db.scalar(
        select(Comment)
        .options(selectinload(Comment.likes), joinedload(Comment.user))
        .where(Comment.id == comment_id)
        .execution_options(populate_existing=True)
    )
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    return comment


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
    await db.flush()
    comment.root_id = comment.id
    await db.commit()
    fetched = await db.scalar(
        select(Comment)
        .options(selectinload(Comment.likes), joinedload(Comment.user))
        .where(Comment.id == comment.id)
        .execution_options(populate_existing=True)
    )
    if fetched is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    await _apply_like_counts(fetched, current_user.id, db)
    event_data = {
        "id": fetched.id,
        "text": fetched.text,
        "article_id": fetched.article_id,
        "user_id": fetched.user_id,
        "parent_id": fetched.parent_id,
        "root_id": fetched.root_id,
        "depth": fetched.depth,
        "likes_count": 0,
        "is_liked": False,
        "created_at": fetched.created_at.isoformat(),
        "updated_at": fetched.updated_at.isoformat(),
    }
    await publish_event(f"article:{fetched.article_id}", "comment_created", event_data)
    return CommentResponse.model_validate(fetched)


@router.get("/", response_model=Page[CommentResponse])
async def list_comments(
    current_user: Annotated[User | None, Depends(get_current_user_optional)],
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    article_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> Page[CommentResponse]:
    stmt = select(Comment).options(selectinload(Comment.likes), joinedload(Comment.user))
    if article_id is not None:
        stmt = stmt.where(Comment.article_id == article_id)

    count_stmt = select(func.count()).select_from(Comment)
    if article_id is not None:
        count_stmt = count_stmt.where(Comment.article_id == article_id)

    count_result = await db.execute(count_stmt)
    total = count_result.scalar_one()

    result = await db.execute(
        stmt.limit(limit).offset(offset).execution_options(populate_existing=True)
    )
    comments = list(result.scalars().all())
    await _apply_like_counts_many(
        comments, current_user.id if current_user else None, db
    )
    return Page[CommentResponse](
        items=[CommentResponse.model_validate(c) for c in comments],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{comment_id}", response_model=CommentResponse)
async def get_comment(
    comment_id: int,
    current_user: Annotated[User | None, Depends(get_current_user_optional)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CommentResponse:
    comment = await _get_comment_with_likes(comment_id, db)
    await _apply_like_counts(comment, current_user.id if current_user else None, db)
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
    comment = await db.scalar(
        select(Comment)
        .options(selectinload(Comment.likes), joinedload(Comment.user))
        .where(Comment.id == comment_id)
        .execution_options(populate_existing=True)
    )
    assert comment is not None
    await _apply_like_counts(comment, current_user.id, db)
    event_data = {
        "id": comment.id,
        "text": comment.text,
        "article_id": comment.article_id,
        "user_id": comment.user_id,
        "parent_id": comment.parent_id,
        "root_id": comment.root_id,
        "depth": comment.depth,
        "likes_count": comment.likes_count,
        "is_liked": comment.is_liked,
        "created_at": comment.created_at.isoformat(),
        "updated_at": comment.updated_at.isoformat(),
    }
    await publish_event(f"article:{comment.article_id}", "comment_updated", event_data)
    return CommentResponse.model_validate(comment)


@router.post("/{comment_id}/like", response_model=LikeResponse)
async def like_comment(
    comment_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> LikeResponse:
    comment = await _get_comment_with_likes(comment_id, db)

    existing = await db.scalar(
        select(Like).where(
            Like.user_id == current_user.id,
            Like.comment_id == comment_id,
        )
    )
    if existing is None:
        db.add(Like(user_id=current_user.id, comment_id=comment_id))
        await db.commit()

    await delete_cache(f"comment:{comment_id}")
    await delete_pattern("comments:list:*")

    comment = await _get_comment_with_likes(comment_id, db)
    await _apply_like_counts(comment, current_user.id, db)
    event_data = {
        "target_type": "comment",
        "target_id": comment_id,
        "article_id": comment.article_id,
        "likes_count": len(comment.likes),
        "user_id": current_user.id,
    }
    await publish_event(f"article:{comment.article_id}", "like_added", event_data)
    return LikeResponse(
        likes_count=len(comment.likes),
        is_liked=comment.is_liked,
    )


@router.delete("/{comment_id}/like", response_model=LikeResponse)
async def unlike_comment(
    comment_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> LikeResponse:
    comment = await _get_comment_with_likes(comment_id, db)

    like = await db.scalar(
        select(Like).where(
            Like.user_id == current_user.id,
            Like.comment_id == comment_id,
        )
    )
    if like is not None:
        await db.delete(like)
        await db.commit()

    await delete_cache(f"comment:{comment_id}")
    await delete_pattern("comments:list:*")

    comment = await _get_comment_with_likes(comment_id, db)
    await _apply_like_counts(comment, current_user.id, db)
    event_data = {
        "target_type": "comment",
        "target_id": comment_id,
        "article_id": comment.article_id,
        "likes_count": len(comment.likes),
        "user_id": current_user.id,
    }
    await publish_event(f"article:{comment.article_id}", "like_removed", event_data)
    return LikeResponse(
        likes_count=len(comment.likes),
        is_liked=comment.is_liked,
    )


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

    article_id = comment.article_id

    # Собираем всю ветку: родитель + все потомки на любых уровнях вложенности.
    to_delete_ids: list[int] = [comment_id]
    frontier: list[int] = [comment_id]
    while frontier:
        result = await db.execute(
            select(Comment.id).where(Comment.parent_id.in_(frontier))
        )
        children = list(result.scalars().all())
        if not children:
            break
        to_delete_ids.extend(children)
        frontier = children

    # Удаляем корень — FK CASCADE (parent_id, root_id) и ORM cascade
    # удаляют всю ветку в БД.
    await db.delete(comment)
    await db.commit()

    # Очистка кэша для каждого удалённого комментария.
    for cid in to_delete_ids:
        await delete_cache(f"comment:{cid}")
    await delete_pattern("comments:list:*")

    # Публикация события удаления для каждого узла ветки.
    for cid in to_delete_ids:
        await publish_event(
            f"article:{article_id}", "comment_deleted", {"id": cid}
        )


@router.post(
    "/{comment_id}/reply",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_reply(
    comment_id: int,
    reply_in: ReplyCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CommentResponse:
    parent = await db.get(Comment, comment_id)
    if parent is None:
        raise HTTPException(status_code=404, detail="Comment not found")

    root_id = parent.root_id if parent.root_id is not None else parent.id
    depth = min(parent.depth + 1, 5)

    comment = Comment(
        text=reply_in.text,
        article_id=parent.article_id,
        user_id=current_user.id,
        parent_id=parent.id,
        root_id=root_id,
        depth=depth,
    )

    db.add(comment)
    await db.commit()
    fetched = await db.scalar(
        select(Comment)
        .options(selectinload(Comment.likes), selectinload(Comment.user))
        .where(Comment.id == comment.id)
        .execution_options(populate_existing=True)
    )
    if fetched is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    await _apply_like_counts(fetched, current_user.id, db)
    event_data = {
        "id": fetched.id,
        "text": fetched.text,
        "article_id": fetched.article_id,
        "user_id": fetched.user_id,
        "parent_id": fetched.parent_id,
        "root_id": fetched.root_id,
        "depth": fetched.depth,
        "likes_count": 0,
        "is_liked": False,
        "created_at": fetched.created_at.isoformat(),
        "updated_at": fetched.updated_at.isoformat(),
    }
    await publish_event(f"article:{fetched.article_id}", "comment_created", event_data)
    return CommentResponse.model_validate(fetched)

