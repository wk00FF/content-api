from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.cache import delete_cache, delete_pattern, get_cache, set_cache
from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user, get_current_user_optional
from app.events import publish_event
from app.models import Article, Category, Comment, Like, Tag, User
from app.schemas.article import ArticleCreate, ArticleResponse
from app.schemas.comment import CommentResponse
from app.schemas.like import LikeResponse
from app.schemas.pagination import Page
from app.utils.slug import generate_unique_slug

router = APIRouter(prefix="/articles", tags=["Articles"])

ALLOWED_COVER_TYPES = {"image/png", "image/jpeg", "image/webp"}
MAX_COVER_SIZE = 5 * 1024 * 1024  # 5 MB
UPLOAD_DIR = Path(settings.upload_dir) / "covers"


async def _authorize_article_write(
    article: Article,
    current_user: User,
) -> None:
    if article.user_id != current_user.id and not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions"
        )


async def _save_cover(
    article_id: int,
    file: UploadFile,
) -> str:
    if file.content_type not in ALLOWED_COVER_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PNG, JPEG, WebP allowed",
        )

    ext = (Path(file.filename or "").suffix.lstrip(".")).lower() or "png"
    if ext not in {"png", "jpg", "jpeg", "webp"}:
        ext = "png"
    if ext == "jpg":
        ext = "jpeg"

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    new_filename = f"{article_id}-{uuid.uuid4()}.{ext}"
    file_path = UPLOAD_DIR / new_filename

    try:
        with open(file_path, "wb") as f:
            total = 0
            while True:
                chunk = await file.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_COVER_SIZE:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail="File too large (max 5MB)",
                    )
                f.write(chunk)
    except Exception:
        file_path.unlink(missing_ok=True)
        raise

    return f"/uploads/covers/{new_filename}"


async def get_article_or_404(
    article_id: int,
    db: AsyncSession,
) -> Article:
    result = await db.execute(
        select(Article)
        .where(Article.id == article_id)
        .options(
            selectinload(Article.category),
            selectinload(Article.user),
            selectinload(Article.tags),
            selectinload(Article.comments),
            selectinload(Article.likes),
        )
        .execution_options(populate_existing=True)
    )
    article = result.scalars().first()
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return article


async def _apply_like_counts(
    article: Article,
    current_user_id: int | None,
    db: AsyncSession,
) -> None:
    article.likes_count = len(article.likes)
    if current_user_id is None:
        article.is_liked = False
        return

    liked = await db.scalar(
        select(Like.id).where(
            Like.user_id == current_user_id,
            Like.article_id == article.id,
        )
    )
    article.is_liked = liked is not None


async def _apply_like_counts_many(
    articles: list[Article],
    current_user_id: int | None,
    db: AsyncSession,
) -> None:
    for article in articles:
        article.likes_count = len(article.likes)

    if current_user_id is None or not articles:
        for article in articles:
            article.is_liked = False
        return

    liked_ids = set(
        (
            await db.scalars(
                select(Like.article_id).where(
                    Like.user_id == current_user_id,
                    Like.article_id.in_([article.id for article in articles]),
                )
            )
        ).all()
    )
    for article in articles:
        article.is_liked = article.id in liked_ids


@router.post("/", response_model=ArticleResponse, status_code=status.HTTP_201_CREATED)
async def create_article(
    article_in: ArticleCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    slug = await generate_unique_slug(db, Article, article_in.title)
    article = Article(
        title=article_in.title,
        slug=slug,
        content=article_in.content,
        user_id=current_user.id,
    )
    if article_in.category_id is not None:
        category = await db.get(Category, article_in.category_id)
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        article.category = category
    if article_in.tag_ids is not None:
        unique_tag_ids = set(article_in.tag_ids)
        tags = (await db.scalars(select(Tag).where(Tag.id.in_(unique_tag_ids)))).all()
        if len(tags) != len(unique_tag_ids):
            raise HTTPException(status_code=404, detail="One or more tags not found")
        article.tags = list(tags)
    db.add(article)
    await db.commit()
    await delete_cache(f"article:{article.id}")
    await delete_pattern("articles:list:*")
    article = await get_article_or_404(article.id, db)
    await _apply_like_counts(article, None, db)
    await publish_event(
        "articles",
        "article_created",
        {
            "id": article.id,
            "title": article.title,
            "slug": article.slug,
            "content": article.content,
            "category_id": article.category_id,
            "user_id": article.user_id,
            "created_at": article.created_at.isoformat(),
            "updated_at": article.updated_at.isoformat(),
            "likes_count": 0,
            "is_liked": False,
        },
    )
    return ArticleResponse.model_validate(article)


@router.get("/", response_model=Page[ArticleResponse])
async def list_articles(
    current_user: Annotated[User | None, Depends(get_current_user_optional)],
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    category_id: int | None = Query(None),
    user_id: int | None = Query(None),
    tag_id: int | None = Query(None),
    search: str | None = Query(None, min_length=1),
    sort_by: Literal["created_at", "updated_at", "title"] = Query("created_at"),
    order: Literal["asc", "desc"] = Query("desc"),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> Page[ArticleResponse]:
    filters = []
    if category_id is not None:
        filters.append(Article.category_id == category_id)
    if user_id is not None:
        filters.append(Article.user_id == user_id)
    if tag_id is not None:
        filters.append(Article.tags.any(Tag.id == tag_id))
    if search is not None:
        filters.append(
            or_(
                Article.title.ilike(f"%{search}%"),
                Article.content.ilike(f"%{search}%"),
            )
        )

    sort_column = getattr(Article, sort_by)
    sort_expr = sort_column.asc() if order == "asc" else sort_column.desc()

    is_default_list = (
        offset == 0
        and category_id is None
        and user_id is None
        and tag_id is None
        and search is None
        and sort_by == "created_at"
        and order == "desc"
    )

    if is_default_list:
        cached = await get_cache(f"articles:list:default:{limit}")
        if cached is not None:
            page = Page[ArticleResponse].model_validate_json(cached)
            if current_user is not None:
                liked_ids = set(
                    (
                        await db.scalars(
                            select(Like.article_id).where(
                                Like.user_id == current_user.id,
                                Like.article_id.in_(
                                    [article.id for article in page.items]
                                ),
                            )
                        )
                    ).all()
                )
                for article in page.items:
                    article.is_liked = article.id in liked_ids
            else:
                for article in page.items:
                    article.is_liked = False
            return page

    count_stmt = select(func.count()).select_from(Article).where(*filters)
    total = (await db.execute(count_stmt)).scalar_one()

    result = await db.execute(
        select(Article)
        .where(*filters)
        .order_by(sort_expr)
        .options(
            selectinload(Article.category),
            selectinload(Article.user),
            selectinload(Article.tags),
            selectinload(Article.comments),
            selectinload(Article.likes),
        )
        .limit(limit)
        .offset(offset)
    )
    articles = list(result.scalars().all())
    await _apply_like_counts_many(articles, current_user.id if current_user else None, db)
    page = Page[ArticleResponse](
        items=[ArticleResponse.model_validate(a) for a in articles],
        total=total,
        limit=limit,
        offset=offset,
    )

    if is_default_list:
        cached_page = page.model_copy(deep=True)
        for item in cached_page.items:
            item.is_liked = False
        await set_cache(f"articles:list:default:{limit}", cached_page.model_dump_json(), expire=60)

    return page


@router.get("/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: int,
    current_user: Annotated[User | None, Depends(get_current_user_optional)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    cached = await get_cache(f"article:{article_id}")
    if cached is not None:
        article_response = ArticleResponse.model_validate_json(cached)
        if current_user is not None:
            liked = await db.scalar(
                select(Like.id).where(
                    Like.user_id == current_user.id,
                    Like.article_id == article_id,
                )
            )
            article_response.is_liked = liked is not None
        return article_response

    article_orm = await get_article_or_404(article_id, db)
    await _apply_like_counts(article_orm, current_user.id if current_user else None, db)
    article_response = ArticleResponse.model_validate(article_orm)
    await set_cache(f"article:{article_id}", article_response.model_dump_json(), expire=60)
    return article_response


@router.get(
    "/{article_id}/comments",
    response_model=list[CommentResponse],
)
async def list_article_comments(
    article_id: int,
    current_user: Annotated[User | None, Depends(get_current_user_optional)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[CommentResponse]:
    article = await db.get(Article, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")

    result = await db.execute(
        select(Comment)
        .options(selectinload(Comment.likes), joinedload(Comment.user))
        .where(Comment.article_id == article_id)
        .order_by(Comment.created_at.asc(), Comment.id.asc())
        .execution_options(populate_existing=True)
    )
    comments = list(result.scalars().all())

    responses: dict[int, CommentResponse] = {}
    for comment in comments:
        resp = CommentResponse.model_validate(comment)
        resp.likes_count = len(comment.likes)
        resp.is_liked = False
        responses[comment.id] = resp

    if current_user is not None and comments:
        liked_ids = set(
            (
                await db.scalars(
                    select(Like.comment_id).where(
                        Like.user_id == current_user.id,
                        Like.comment_id.in_([comment.id for comment in comments]),
                    )
                )
            ).all()
        )
        for comment in comments:
            responses[comment.id].is_liked = comment.id in liked_ids

    roots: list[CommentResponse] = []
    for comment in comments:
        resp = responses[comment.id]
        if comment.parent_id is None:
            roots.append(resp)
        else:
            parent_resp = responses.get(comment.parent_id)
            if parent_resp is not None:
                parent_resp.replies.append(resp)

    return roots


@router.post("/{article_id}/like", response_model=LikeResponse)
async def like_article(
    article_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> LikeResponse:
    article = await get_article_or_404(article_id, db)

    existing = await db.scalar(
        select(Like).where(
            Like.user_id == current_user.id,
            Like.article_id == article_id,
        )
    )
    if existing is None:
        db.add(Like(user_id=current_user.id, article_id=article_id))
        await db.commit()

    await delete_cache(f"article:{article_id}")
    await delete_pattern("articles:list:*")

    article = await get_article_or_404(article_id, db)
    await _apply_like_counts(article, current_user.id, db)
    event_data = {
        "target_type": "article",
        "target_id": article_id,
        "likes_count": len(article.likes),
        "user_id": current_user.id,
    }
    await publish_event("articles", "like_added", event_data)
    await publish_event(f"article:{article_id}", "like_added", event_data)
    return LikeResponse(
        likes_count=len(article.likes),
        is_liked=article.is_liked,
    )


@router.delete("/{article_id}/like", response_model=LikeResponse)
async def unlike_article(
    article_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> LikeResponse:
    article = await get_article_or_404(article_id, db)

    like = await db.scalar(
        select(Like).where(
            Like.user_id == current_user.id,
            Like.article_id == article_id,
        )
    )
    if like is not None:
        await db.delete(like)
        await db.commit()

    await delete_cache(f"article:{article_id}")
    await delete_pattern("articles:list:*")

    article = await get_article_or_404(article_id, db)
    await _apply_like_counts(article, current_user.id, db)
    event_data = {
        "target_type": "article",
        "target_id": article_id,
        "likes_count": len(article.likes),
        "user_id": current_user.id,
    }
    await publish_event("articles", "like_removed", event_data)
    await publish_event(f"article:{article_id}", "like_removed", event_data)
    return LikeResponse(
        likes_count=len(article.likes),
        is_liked=article.is_liked,
    )


@router.put("/{article_id}", response_model=ArticleResponse)
async def update_article(
    article_id: int,
    article_in: ArticleCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    article = await get_article_or_404(article_id, db)

    if article.user_id != current_user.id and not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    article.title = article_in.title
    article.slug = await generate_unique_slug(db, Article, article_in.title, exclude_id=article_id)
    article.content = article_in.content

    if article_in.category_id is not None:
        category = await db.get(Category, article_in.category_id)
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        article.category = category
    else:
        article.category = None  # type: ignore[assignment]
        article.category_id = None

    if article_in.tag_ids is not None:
        unique_tag_ids = set(article_in.tag_ids)
        tags = (await db.scalars(select(Tag).where(Tag.id.in_(unique_tag_ids)))).all()
        if len(tags) != len(unique_tag_ids):
            raise HTTPException(status_code=404, detail="One or more tags not found")
        article.tags = list(tags)
    else:
        article.tags = []

    await db.commit()
    await delete_cache(f"article:{article.id}")
    await delete_pattern("articles:list:*")
    article = await get_article_or_404(article.id, db)
    await _apply_like_counts(article, current_user.id, db)
    event_data = {
        "id": article.id,
        "title": article.title,
        "slug": article.slug,
        "content": article.content,
        "category_id": article.category_id,
        "user_id": article.user_id,
        "created_at": article.created_at.isoformat(),
        "updated_at": article.updated_at.isoformat(),
        "likes_count": article.likes_count,
        "is_liked": article.is_liked,
    }
    await publish_event("articles", "article_updated", event_data)
    await publish_event(f"article:{article.id}", "article_updated", event_data)
    return ArticleResponse.model_validate(article)


@router.post("/{article_id}/cover", response_model=ArticleResponse)
async def upload_article_cover(
    article_id: int,
    file: Annotated[UploadFile, File()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    article = await get_article_or_404(article_id, db)
    await _authorize_article_write(article, current_user)

    old_cover_url = article.cover_url

    cover_url = await _save_cover(article_id, file)

    article.cover_url = cover_url
    await db.commit()
    await db.refresh(article)

    # Удаляем старый файл с диска только после успешного коммита транзакции.
    if old_cover_url and old_cover_url != cover_url:
        filename = old_cover_url.rsplit("/", 1)[-1]
        file_path = UPLOAD_DIR / filename
        file_path.unlink(missing_ok=True)

    await delete_cache(f"article:{article_id}")
    await delete_pattern("articles:list:*")

    article = await get_article_or_404(article_id, db)
    await _apply_like_counts(article, current_user.id, db)
    await publish_event(
        "articles",
        "article_cover_updated",
        {
            "id": article.id,
            "title": article.title,
            "slug": article.slug,
            "cover_url": article.cover_url,
            "user_id": article.user_id,
            "updated_at": article.updated_at.isoformat(),
        },
    )
    await publish_event(
        f"article:{article.id}",
        "article_cover_updated",
        {
            "id": article.id,
            "title": article.title,
            "slug": article.slug,
            "cover_url": article.cover_url,
            "user_id": article.user_id,
            "updated_at": article.updated_at.isoformat(),
        },
    )
    return ArticleResponse.model_validate(article)


@router.delete("/{article_id}/cover", response_model=ArticleResponse)
async def delete_article_cover(
    article_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    article = await get_article_or_404(article_id, db)
    await _authorize_article_write(article, current_user)

    cover_url = article.cover_url
    article.cover_url = None
    await db.commit()
    await db.refresh(article)

    # Удаляем файл с диска только после успешного коммита транзакции.
    if cover_url:
        filename = cover_url.rsplit("/", 1)[-1]
        file_path = UPLOAD_DIR / filename
        file_path.unlink(missing_ok=True)

    await delete_cache(f"article:{article_id}")
    await delete_pattern("articles:list:*")

    article = await get_article_or_404(article_id, db)
    await _apply_like_counts(article, current_user.id, db)
    await publish_event(
        "articles",
        "article_cover_deleted",
        {
            "id": article.id,
            "title": article.title,
            "slug": article.slug,
            "cover_url": article.cover_url,
            "user_id": article.user_id,
            "updated_at": article.updated_at.isoformat(),
        },
    )
    await publish_event(
        f"article:{article.id}",
        "article_cover_deleted",
        {
            "id": article.id,
            "title": article.title,
            "slug": article.slug,
            "cover_url": article.cover_url,
            "user_id": article.user_id,
            "updated_at": article.updated_at.isoformat(),
        },
    )
    return ArticleResponse.model_validate(article)


@router.delete("/{article_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_article(
    article_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    article = await get_article_or_404(article_id, db)

    if article.user_id != current_user.id and not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    cover_url = article.cover_url

    # Сначала удаляем в БД (каскад FK удалит комментарии любой вложенности и лайки),
    # затем чистим кэш — чтобы не было рассинхрона при ошибке коммита.
    await db.delete(article)
    await db.commit()

    # Удаляем файл обложки только после успешного коммита транзакции.
    if cover_url:
        filename = cover_url.rsplit("/", 1)[-1]
        file_path = UPLOAD_DIR / filename
        file_path.unlink(missing_ok=True)

    await delete_cache(f"article:{article_id}")
    await delete_pattern("articles:list:*")
    await delete_pattern("comments:list:*")
    await delete_pattern("comment:*")
    await publish_event("articles", "article_deleted", {"id": article_id})
    await publish_event(f"article:{article_id}", "article_deleted", {"id": article_id})
