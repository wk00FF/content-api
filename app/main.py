from fastapi import FastAPI

from app.config import settings
from app.database import engine
from app.models.base import Base
from app.models.article import Article
from app.routers.articles import router
from app.routers.categories import router as categories_router
from app.routers.tags import router as tags_router
from app.routers.authors import router as authors_router
from app.routers.comments import router as comments_router

app = FastAPI(title=settings.app_name)

app.include_router(router)
app.include_router(categories_router)
app.include_router(tags_router)
app.include_router(authors_router)
app.include_router(comments_router)

@app.get("/", response_model=dict)
def root() -> dict:
    return {"status": "ok", "app": settings.app_name}
