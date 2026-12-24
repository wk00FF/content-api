from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.cache import delete_cache, delete_pattern, get_cache, set_cache
from app.database import get_db
from app.dependencies import get_current_user
from app.models import Article, Category, Tag, User
from app.schemas.article import ArticleCreate, ArticleResponse
from app.schemas.pagination import Page
from app.utils.slug import generate_unique_slug

router = APIRouter(prefix="/articles", tags=["Articles"])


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
        )
    )
    article = result.scalars().first()
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return article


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
    return ArticleResponse.model_validate(article)


@router.get("/", response_model=Page[ArticleResponse])
async def list_articles(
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

    count_stmt = select(func.count()).select_from(Article).where(*filters)
    total = (await db.execute(count_stmt)).scalar_one()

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
        cached = await get_cache("articles:list:default")
        if cached is not None:
            return Page[ArticleResponse].model_validate_json(cached)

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
        )
        .limit(limit)
        .offset(offset)
    )
    articles = result.scalars().all()
    page = Page[ArticleResponse](
        items=[ArticleResponse.model_validate(a) for a in articles],
        total=total,
        limit=limit,
        offset=offset,
    )

    if is_default_list:
        await set_cache("articles:list:default", page.model_dump_json(), expire=60)

    return page


@router.get("/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    cached = await get_cache(f"article:{article_id}")
    if cached is not None:
        return ArticleResponse.model_validate_json(cached)

    article = await get_article_or_404(article_id, db)
    article_response = ArticleResponse.model_validate(article)
    await set_cache(f"article:{article_id}", article_response.model_dump_json(), expire=60)
    return article_response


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

    await delete_cache(f"article:{article_id}")
    await delete_pattern("articles:list:*")
    await db.delete(article)
    await db.commit()
