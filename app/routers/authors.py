
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Author
from app.schemas.author import AuthorCreate, AuthorResponse

router = APIRouter(prefix="/authors", tags=["Authors"])


@router.post("/", response_model=AuthorResponse, status_code=status.HTTP_201_CREATED)
async def create_author(
    author_in: AuthorCreate,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> AuthorResponse:
    author = Author(
        name=author_in.name,
        email=author_in.email,
    )

    db.add(author)
    await db.commit()
    await db.refresh(author)
    return AuthorResponse.model_validate(author)


@router.get("/", response_model=list[AuthorResponse])
async def list_authors(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[AuthorResponse]:
    result = await db.execute(select(Author))
    authors = result.scalars().all()
    return [AuthorResponse.model_validate(author) for author in authors]


@router.get("/{author_id}", response_model=AuthorResponse)
async def get_author(
    author_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> AuthorResponse:
    author = await db.get(Author, author_id)
    if author is None:
        raise HTTPException(status_code=404, detail="Author not found")
    return AuthorResponse.model_validate(author)


@router.put("/{author_id}", response_model=AuthorResponse)
async def update_author(
    author_id: int,
    author_in: AuthorCreate,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> AuthorResponse:
    author = await db.get(Author, author_id)
    if author is None:
        raise HTTPException(status_code=404, detail="Author not found")

    author.name = author_in.name
    author.email = author_in.email

    await db.commit()
    await db.refresh(author)
    return AuthorResponse.model_validate(author)


@router.delete("/{author_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_author(
    author_id: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    author = await db.get(Author, author_id)
    if author is None:
        raise HTTPException(status_code=404, detail="Author not found")

    await db.delete(author)
    await db.commit()