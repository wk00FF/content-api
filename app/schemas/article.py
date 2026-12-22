from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.author import AuthorResponse
from app.schemas.category import CategoryResponse
from app.schemas.comment import CommentResponse
from app.schemas.tag import TagResponse


class ArticleCreate(BaseModel):
    title: str
    slug: str
    content: str | None = None
    category_id: int | None = None
    author_id: int | None = None
    tag_ids: list[int] | None = None


class ArticleResponse(BaseModel):
    id: int
    title: str
    slug: str
    content: str | None = None
    category: CategoryResponse | None = None
    author: AuthorResponse | None = None
    tags: list[TagResponse] = []
    comments: list[CommentResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
