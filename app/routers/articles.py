from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.article import Article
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
    db.add(article)
    await db.commit()
    await db.refresh(article)
    return ArticleResponse.model_validate(article)

@router.get("/", response_model=List[ArticleResponse])
async def list_articles(
    db: AsyncSession = Depends(get_db),
) -> List[ArticleResponse]:
    result = await db.execute(select(Article))
    articles = result.scalars().all()
    return [ArticleResponse.model_validate(a) for a in articles]
