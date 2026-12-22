from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CommentCreate(BaseModel):
    text: str
    article_id: int


class CommentResponse(BaseModel):
    id: int
    text: str
    article_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)