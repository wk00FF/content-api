from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AuthorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr


class AuthorResponse(BaseModel):
    id: int
    name: str
    email: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
