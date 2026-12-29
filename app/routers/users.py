import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi import UploadFile, File, HTTPException
from sqlalchemy import func, select

from app.dependencies import DbSession, get_current_superuser, get_current_user
from app.events import publish_event
from app.models.user import User
from app.schemas.auth import ChangePasswordRequest
from app.schemas.pagination import Page
from app.schemas.user import UserResponse, UserUpdate
from app.security import hash_password, verify_password

allowed_types = {"image/png", "image/jpeg", "image/webp"}
MAX_FILE_SIZE = 2 * 1024 * 1024  # 2 MB
UPLOAD_DIR = Path("/app/uploads/avatars")

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.put("/me", response_model=UserResponse)
async def update_me(
    payload: UserUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
) -> UserResponse:
    if payload.email is not None:
        result = await db.execute(select(User).where(User.email == payload.email))
        existing = result.scalar_one_or_none()
        if existing is not None and existing.id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered",
            )
        current_user.email = payload.email

    if payload.name is not None:
        current_user.name = payload.name

    await db.commit()
    await db.refresh(current_user)
    await publish_event(
        "users",
        "user_updated",
        {
            "id": current_user.id,
            "email": current_user.email,
            "name": current_user.name,
            "is_active": current_user.is_active,
            "is_superuser": current_user.is_superuser,
            "created_at": current_user.created_at.isoformat(),
        },
    )
    return UserResponse.model_validate(current_user)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def update_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
) -> Response:
    if not verify_password(payload.old_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Old password is incorrect",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    await db.commit()
    await db.refresh(current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/", response_model=Page[UserResponse])
async def list_users(
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: DbSession,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[UserResponse]:
    count_result = await db.execute(select(func.count()).select_from(User))
    total = count_result.scalar_one()

    result = await db.execute(select(User).order_by(User.id).limit(limit).offset(offset))
    users = result.scalars().all()
    return Page[UserResponse](
        items=[UserResponse.model_validate(u) for u in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: int,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: DbSession,
) -> UserResponse:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserResponse.model_validate(user)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int,
    current_user: Annotated[User, Depends(get_current_superuser)],
    db: DbSession,
) -> Response:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete yourself",
        )

    await db.delete(user)
    await db.commit()
    await publish_event("users", "user_deleted", {"id": user_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/avatar", response_model=UserResponse)
async def upload_avatar(
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
    file: Annotated[UploadFile, File()],
) -> UserResponse:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if not file.filename:
        raise HTTPException(status_code=400, detail="File name is missing")

    allowed_types = {"image/png", "image/jpeg", "image/webp"}
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=415, detail="Only PNG, JPEG, WebP allowed")

    content = await file.read()
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 2MB)")

    ext = file.filename.split(".")[-1].lower()
    new_filename = f"{current_user.id}-{uuid.uuid4()}.{ext}"
    file_path = UPLOAD_DIR / new_filename

    with open(file_path, "wb") as f:
        f.write(content)

    current_user.avatar_url = f"/uploads/avatars/{new_filename}"
    await db.commit()
    await db.refresh(current_user)
    return UserResponse.model_validate(current_user)