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


@app.post("/init-db", response_model=dict)
async def init_db() -> dict:
    # NOT production-ready: never use create_all as a production solution.
    # Use Alembic migrations instead.
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return {"status": "tables created"}
