from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_superuser
from app.events import publish_event
from app.models import Tag, User
from app.schemas.tag import TagCreate, TagResponse
from app.utils.slug import generate_unique_slug

router = APIRouter(prefix="/tags", tags=["Tags"])


@router.post("/", response_model=TagResponse, status_code=status.HTTP_201_CREATED)
async def create_tag(
    tag_in: TagCreate,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> TagResponse:
    slug = await generate_unique_slug(db, Tag, tag_in.name)
    tag = Tag(
        name=tag_in.name,
        slug=slug,
    )

    db.add(tag)
    await db.commit()
    await db.refresh(tag)
    await publish_event(
        "tags",
        "tag_created",
        {
            "id": tag.id,
            "name": tag.name,
            "slug": tag.slug,
            "created_at": tag.created_at.isoformat(),
        },
    )
    return TagResponse.model_validate(tag)


@router.get("/", response_model=list[TagResponse])
async def list_tags(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[TagResponse]:
    result = await db.execute(select(Tag))
    tags = result.scalars().all()
    return [TagResponse.model_validate(tag) for tag in tags]


@router.get("/{tag_id}", response_model=TagResponse)
async def get_tag(
    tag_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> TagResponse:
    tag = await db.get(Tag, tag_id)
    if tag is None:
        raise HTTPException(status_code=404, detail="Tag not found")
    return TagResponse.model_validate(tag)


@router.put("/{tag_id}", response_model=TagResponse)
async def update_tag(
    tag_id: int,
    tag_in: TagCreate,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> TagResponse:
    tag = await db.get(Tag, tag_id)
    if tag is None:
        raise HTTPException(status_code=404, detail="Tag not found")

    tag.name = tag_in.name
    tag.slug = await generate_unique_slug(db, Tag, tag_in.name, exclude_id=tag_id)

    await db.commit()
    await db.refresh(tag)
    await publish_event(
        "tags",
        "tag_updated",
        {
            "id": tag.id,
            "name": tag.name,
            "slug": tag.slug,
            "created_at": tag.created_at.isoformat(),
        },
    )
    return TagResponse.model_validate(tag)


@router.delete("/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tag(
    tag_id: int,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    tag = await db.get(Tag, tag_id)
    if tag is None:
        raise HTTPException(status_code=404, detail="Tag not found")

    await db.delete(tag)
    await db.commit()
    await publish_event("tags", "tag_deleted", {"id": tag_id})
