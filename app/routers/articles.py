from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import Article, Category, Tag, User
from app.schemas.article import ArticleCreate, ArticleResponse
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
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    slug = await generate_unique_slug(db, Article, article_in.title)
    article = Article(
        title=article_in.title,
        slug=slug,
        content=article_in.content,
    )
    if article_in.category_id is not None:
        category = await db.get(Category, article_in.category_id)
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        article.category = category
    if article_in.user_id is not None:
        user = await db.get(User, article_in.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        article.user = user
    if article_in.tag_ids is not None:
        unique_tag_ids = set(article_in.tag_ids)
        tags = (await db.scalars(select(Tag).where(Tag.id.in_(unique_tag_ids)))).all()
        if len(tags) != len(unique_tag_ids):
            raise HTTPException(status_code=404, detail="One or more tags not found")
        article.tags = list(tags)
    db.add(article)
    await db.commit()
    article = await get_article_or_404(article.id, db)
    return ArticleResponse.model_validate(article)


@router.get("/", response_model=list[ArticleResponse])
async def list_articles(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[ArticleResponse]:
    result = await db.execute(
        select(Article).options(
            selectinload(Article.category),
            selectinload(Article.user),
            selectinload(Article.tags),
            selectinload(Article.comments),
        )
    )
    articles = result.scalars().all()
    return [ArticleResponse.model_validate(a) for a in articles]


@router.get("/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    article = await get_article_or_404(article_id, db)
    return ArticleResponse.model_validate(article)


@router.put("/{article_id}", response_model=ArticleResponse)
async def update_article(
    article_id: int,
    article_in: ArticleCreate,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ArticleResponse:
    article = await get_article_or_404(article_id, db)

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

    if article_in.user_id is not None:
        user = await db.get(User, article_in.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        article.user = user
    else:
        article.user = None  # type: ignore[assignment]
        article.user_id = None

    if article_in.tag_ids is not None:
        unique_tag_ids = set(article_in.tag_ids)
        tags = (await db.scalars(select(Tag).where(Tag.id.in_(unique_tag_ids)))).all()
        if len(tags) != len(unique_tag_ids):
            raise HTTPException(status_code=404, detail="One or more tags not found")
        article.tags = list(tags)
    else:
        article.tags = []

    await db.commit()
    article = await get_article_or_404(article.id, db)
    return ArticleResponse.model_validate(article)


@router.delete("/{article_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    article = await get_article_or_404(article_id, db)

    await db.delete(article)
    await db.commit()
