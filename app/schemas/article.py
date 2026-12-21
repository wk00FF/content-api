from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ArticleCreate(BaseModel):
    title: str
    slug: str
    content: str | None = None


class ArticleResponse(BaseModel):
    id: int
    title: str
    slug: str
    content: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
