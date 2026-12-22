
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Article, Comment
from app.schemas.comment import CommentCreate, CommentResponse

router = APIRouter(prefix="/comments", tags=["Comments"])


@router.post("/", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
async def create_comment(
    comment_in: CommentCreate,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CommentResponse:
    article = await db.get(Article, comment_in.article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")

    comment = Comment(
        text=comment_in.text,
        article_id=comment_in.article_id,
    )

    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return CommentResponse.model_validate(comment)


@router.get("/", response_model=list[CommentResponse])
async def list_comments(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[CommentResponse]:
    result = await db.execute(select(Comment))
    comments = result.scalars().all()
    return [CommentResponse.model_validate(comment) for comment in comments]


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
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CommentResponse:
    comment = await db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found")

    comment.text = comment_in.text
    comment.article_id = comment_in.article_id

    await db.commit()
    await db.refresh(comment)
    return CommentResponse.model_validate(comment)


@router.delete("/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_comment(
    comment_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    comment = await db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found")

    await db.delete(comment)
    await db.commit()