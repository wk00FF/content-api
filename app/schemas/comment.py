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
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
