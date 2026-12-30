import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.cache import close_redis
from app.config import settings
from app.database import AsyncSessionLocal, engine
from app.events import start_pubsub_listener, stop_pubsub_listener
from app.routers.articles import router
from app.routers.auth import router as auth_router
from app.routers.categories import router as categories_router
from app.routers.comments import router as comments_router
from app.routers.tags import router as tags_router
from app.routers.users import router as users_router
from app.startup import create_admin_if_not_exists
from app.ws import router as ws_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    pubsub_task = None
    try:
        pubsub_task = await start_pubsub_listener()
    except Exception:
        pass
    async with AsyncSessionLocal() as db:
        await create_admin_if_not_exists(db)
    yield
    # 1. Остановить фоновую задачу PubSub (в её finally закроется PubSub-объект).
    try:
        await stop_pubsub_listener(pubsub_task)
    except Exception:
        logger.exception("PubSub listener stop failed")
    # 2. Закрыть глобальный Redis-клиент — даже если остановка listener упала.
    try:
        await close_redis()
    except Exception:
        logger.exception("Redis close failed")
    # 3. Освободить пул соединений SQLAlchemy.
    await engine.dispose()


app = FastAPI(title=settings.app_name, lifespan=lifespan)

Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(router, prefix=settings.api_v1_prefix)
app.include_router(categories_router, prefix=settings.api_v1_prefix)
app.include_router(tags_router, prefix=settings.api_v1_prefix)
app.include_router(comments_router, prefix=settings.api_v1_prefix)
app.include_router(users_router, prefix=settings.api_v1_prefix)
app.include_router(ws_router)

# Mount uploads with configurable path
UPLOAD_DIR = Path(settings.upload_dir)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    detail = "Resource already exists"
    orig = getattr(exc, "orig", None)
    if orig is not None:
        msg = str(orig)
        if "duplicate key" in msg:
            detail = "Resource already exists (duplicate key)"
        elif "unique constraint" in msg.lower():
            detail = "Resource already exists (unique constraint)"
    return JSONResponse(status_code=409, content={"detail": detail})


@app.get("/")
def root() -> dict:
    return {"status": "ok", "app": settings.app_name}


@app.get("/health")
async def health() -> dict:
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
