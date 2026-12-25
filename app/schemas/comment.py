from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CommentCreate(BaseModel):
    text: str = Field(min_length=1)
    article_id: int


class CommentResponse(BaseModel):
    id: int
    text: str
    article_id: int
    user_id: int | None = None
    parent_id: int | None = None
    root_id: int | None = None
    depth: int = 0
    likes_count: int = 0
    is_liked: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
