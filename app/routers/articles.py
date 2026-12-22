from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import Article, Author, Category, Tag
from app.schemas.article import ArticleCreate, ArticleResponse

router = APIRouter(prefix="/articles", tags=["Articles"])

@router.post("/", response_model=ArticleResponse)
async def create_article(
    article_in: ArticleCreate,
    db: AsyncSession = Depends(get_db),
) -> ArticleResponse:
    article = Article(
        title=article_in.title,
        slug=article_in.slug,
        content=article_in.content,
    )
    if article_in.category_id is not None:
        category = await db.get(Category, article_in.category_id)
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        article.category = category
    if article_in.author_id is not None:
        author = await db.get(Author, article_in.author_id)
        if author is None:
            raise HTTPException(status_code=404, detail="Author not found")
        article.author = author
    if article_in.tag_ids is not None:
        tags = (await db.scalars(select(Tag).where(Tag.id.in_(article_in.tag_ids)))).all()
        if len(tags) != len(article_in.tag_ids):
            raise HTTPException(status_code=404, detail="One or more tags not found")
        article.tags = tags
    db.add(article)
    await db.commit()
    result = await db.execute(
        select(Article)
        .where(Article.id == article.id)
        .options(
            selectinload(Article.category),
            selectinload(Article.author),
            selectinload(Article.tags),
            selectinload(Article.comments),
        )
    )
    article = result.scalars().first()
    return ArticleResponse.model_validate(article)

@router.get("/", response_model=List[ArticleResponse])
async def list_articles(
    db: AsyncSession = Depends(get_db),
) -> List[ArticleResponse]:
    result = await db.execute(
        select(Article).options(
            selectinload(Article.category),
            selectinload(Article.author),
            selectinload(Article.tags),
            selectinload(Article.comments),
        )
    )
    articles = result.scalars().all()
    return [ArticleResponse.model_validate(a) for a in articles]

@router.get("/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),
) -> ArticleResponse:
    result = await db.execute(
        select(Article)
        .where(Article.id == article_id)
        .options(
            selectinload(Article.category),
            selectinload(Article.author),
            selectinload(Article.tags),
            selectinload(Article.comments),
        )
    )
    article = result.scalars().first()
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return ArticleResponse.model_validate(article)
