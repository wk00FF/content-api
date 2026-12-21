from fastapi import FastAPI

from app.config import settings
from app.database import engine
from app.models.base import Base
from app.models.article import Article
from app.routers.articles import router

app = FastAPI(title=settings.app_name)

app.include_router(router)

@app.get("/", response_model=dict)
def root() -> dict:
    return {"status": "ok", "app": settings.app_name}
