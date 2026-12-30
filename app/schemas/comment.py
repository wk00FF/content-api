from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.user import UserResponse


class CommentCreate(BaseModel):
    text: str = Field(min_length=1)
    article_id: int


class CommentUpdate(BaseModel):
    text: str = Field(min_length=1)


class ReplyCreate(BaseModel):
    text: str = Field(min_length=1)


class CommentUser(UserResponse):
    model_config = ConfigDict(from_attributes=True)


class CommentResponse(BaseModel):
    id: int
    text: str
    article_id: int
    user_id: int | None = None
    user: CommentUser | None = None
    parent_id: int | None = None
    root_id: int | None = None
    depth: int = 0
    likes_count: int = 0
    is_liked: bool = False
    created_at: datetime
    updated_at: datetime
    replies: list[CommentResponse] = []

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="before")
    @classmethod
    def _ensure_replies(cls, data: object) -> object:
        if hasattr(data, "__table__"):
            d = {c.name: getattr(data, c.name) for c in data.__table__.columns}
            d["replies"] = []
            for attr in ("likes_count", "is_liked", "user"):
                if hasattr(data, attr):
                    d[attr] = getattr(data, attr)
            return d
        if isinstance(data, dict) and "replies" not in data:
            data["replies"] = []
        return data


CommentResponse.model_rebuild()
