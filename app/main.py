from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import engine
from app.routers.articles import router
from app.routers.categories import router as categories_router
from app.routers.tags import router as tags_router
from app.routers.authors import router as authors_router
from app.routers.comments import router as comments_router

app = FastAPI(title=settings.app_name)

app.include_router(router, prefix=settings.api_v1_prefix)
app.include_router(categories_router, prefix=settings.api_v1_prefix)
app.include_router(tags_router, prefix=settings.api_v1_prefix)
app.include_router(authors_router, prefix=settings.api_v1_prefix)
app.include_router(comments_router, prefix=settings.api_v1_prefix)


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


@app.get("/", response_model=dict)
def root() -> dict:
    return {"status": "ok", "app": settings.app_name}
