from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.category import CategoryResponse
from app.schemas.comment import CommentResponse
from app.schemas.tag import TagResponse
from app.schemas.user import UserResponse


class ArticleCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str | None = None
    category_id: int | None = None
    tag_ids: list[int] | None = None

    @field_validator("tag_ids", mode="before")
    @classmethod
    def deduplicate_tag_ids(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return None
        return list(dict.fromkeys(v))


class ArticleResponse(BaseModel):
    id: int
    title: str
    slug: str
    content: str | None = None
    cover_url: str | None = None
    category: CategoryResponse | None = None
    user: UserResponse | None = None
    tags: list[TagResponse] = []
    comments: list[CommentResponse] = []
    likes_count: int = 0
    is_liked: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
