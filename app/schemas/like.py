from pydantic import BaseModel


class LikeResponse(BaseModel):
    likes_count: int
    is_liked: bool