from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import WS_TICKET_TTL, issue_ws_ticket
from app.database import get_db
from app.dependencies import get_current_superuser
from app.events import publish_event
from app.models.user import User
from app.schemas.auth import RefreshRequest, Token
from app.schemas.user import UserCreate, UserResponse
from app.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Auth"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    user_in: UserCreate,
    db: DbSession,
) -> UserResponse:
    result = await db.execute(select(User).where(User.email == user_in.email))
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    user = User(
        email=user_in.email,
        name=user_in.name,
        hashed_password=hash_password(user_in.password),
        is_active=True,
        is_superuser=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    await publish_event(
        "users",
        "user_created",
        {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "is_active": user.is_active,
            "is_superuser": user.is_superuser,
            "created_at": user.created_at.isoformat(),
        },
    )
    return UserResponse.model_validate(user)


@router.post("/login", response_model=Token)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DbSession,
) -> Token:
    result = await db.execute(select(User).where(User.email == form.username))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(form.password, user.hashed_password):
        raise _unauthorized("Incorrect email or password")

    if not user.is_active:
        raise _unauthorized("Incorrect email or password")

    return Token(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
    )


class WsTicketResponse(BaseModel):
    ticket: str
    expires_in: int


@router.post("/ws-ticket", response_model=WsTicketResponse)
async def create_ws_ticket(
    current_user: Annotated[User, Depends(get_current_superuser)],
) -> WsTicketResponse:
    try:
        ticket = await issue_ws_ticket(current_user.id)
    except Exception as e:
        raise HTTPException(status_code=503, detail="Redis unavailable") from e
    return WsTicketResponse(ticket=ticket, expires_in=WS_TICKET_TTL)


@router.post("/refresh", response_model=Token)
async def refresh(
    payload: RefreshRequest,
    db: DbSession,
) -> Token:
    try:
        token_payload = decode_token(payload.refresh_token)
    except Exception:
        raise _unauthorized("Invalid refresh token") from None

    if token_payload.get("type") != "refresh":
        raise _unauthorized("Invalid refresh token")

    try:
        user_id = int(token_payload["sub"])
    except (KeyError, TypeError, ValueError):
        raise _unauthorized("Invalid refresh token") from None

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Invalid refresh token")

    return Token(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
    )