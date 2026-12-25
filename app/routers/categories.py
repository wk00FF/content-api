from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_superuser
from app.events import publish_event
from app.models import Category, User
from app.schemas.category import CategoryCreate, CategoryResponse
from app.utils.slug import generate_unique_slug

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.post("/", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_category(
    category_in: CategoryCreate,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CategoryResponse:
    slug = await generate_unique_slug(db, Category, category_in.name)
    category = Category(
        name=category_in.name,
        slug=slug,
    )

    db.add(category)
    await db.commit()
    await db.refresh(category)
    await publish_event(
        "categories",
        "category_created",
        {
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
            "created_at": category.created_at.isoformat(),
        },
    )
    return CategoryResponse.model_validate(category)


@router.get("/", response_model=list[CategoryResponse])
async def list_categories(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[CategoryResponse]:
    result = await db.execute(select(Category))
    categories = result.scalars().all()
    return [CategoryResponse.model_validate(category) for category in categories]


@router.get("/{category_id}", response_model=CategoryResponse)
async def get_category(
    category_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CategoryResponse:
    category = await db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    return CategoryResponse.model_validate(category)


@router.put("/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: int,
    category_in: CategoryCreate,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CategoryResponse:
    category = await db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    category.name = category_in.name
    category.slug = await generate_unique_slug(
        db, Category, category_in.name, exclude_id=category_id
    )

    await db.commit()
    await db.refresh(category)
    await publish_event(
        "categories",
        "category_updated",
        {
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
            "created_at": category.created_at.isoformat(),
        },
    )
    return CategoryResponse.model_validate(category)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: int,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    category = await db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    await db.delete(category)
    await db.commit()
    await publish_event("categories", "category_deleted", {"id": category_id})
