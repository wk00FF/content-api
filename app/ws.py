from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import consume_ws_ticket
from app.database import get_db
from app.models.user import User
from app.security import decode_token

router = APIRouter()


class ConnectionManager:
    """Менеджер WebSocket-соединений с каналами."""

    def __init__(self) -> None:
        self.channels: dict[str, set[WebSocket]] = {}

    async def connect(self, ws: WebSocket, channel: str) -> None:
        await ws.accept()
        self.channels.setdefault(channel, set()).add(ws)

    def disconnect(self, ws: WebSocket, channel: str) -> None:
        sockets = self.channels.get(channel)
        if sockets is None:
            return
        sockets.discard(ws)
        if not sockets:
            del self.channels[channel]

    async def broadcast(self, channel: str, message: dict[str, Any]) -> None:
        sockets = list(self.channels.get(channel, ()))
        if not sockets:
            return
        dead: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws, channel)


manager = ConnectionManager()


def build_event(event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": event_type,
        "data": data,
        "event_id": str(uuid4()),
        "ts": datetime.now(UTC).isoformat(),
    }


async def _validate_ws_token(
    token: str | None, db: AsyncSession
) -> User | None:
    """Валидирует WS-токен. Возвращает пользователя или None."""
    if token is None:
        return None
    try:
        payload = decode_token(token)
    except Exception:
        return None

    if payload.get("type") != "access":
        return None

    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


@router.websocket("/ws/article/{article_id}")
async def ws_article(
    ws: WebSocket,
    article_id: int,
    token: str | None = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    channel = f"article:{article_id}"
    if token is not None:
        user = await _validate_ws_token(token, db)
        if user is None:
            await ws.accept()
            await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    await manager.connect(ws, channel)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws, channel)


@router.websocket("/ws/articles")
async def ws_articles(
    ws: WebSocket,
    token: str | None = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    channel = "articles"
    if token is not None:
        user = await _validate_ws_token(token, db)
        if user is None:
            await ws.accept()
            await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    await manager.connect(ws, channel)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws, channel)


@router.websocket("/ws/categories")
async def ws_categories(
    ws: WebSocket,
    token: str | None = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    channel = "categories"
    if token is not None:
        user = await _validate_ws_token(token, db)
        if user is None:
            await ws.accept()
            await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    await manager.connect(ws, channel)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws, channel)


@router.websocket("/ws/tags")
async def ws_tags(
    ws: WebSocket,
    token: str | None = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    channel = "tags"
    if token is not None:
        user = await _validate_ws_token(token, db)
        if user is None:
            await ws.accept()
            await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    await manager.connect(ws, channel)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws, channel)


@router.websocket("/ws/users")
async def ws_users(
    ws: WebSocket,
    ticket: str | None = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    channel = "users"
    if ticket is None:
        await ws.accept()
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    try:
        user_id = await consume_ws_ticket(ticket)
    except Exception:
        await ws.accept()
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    if user_id is None:
        await ws.accept()
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    user = await db.get(User, user_id)
    if user is None or not user.is_active or not user.is_superuser:
        await ws.accept()
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await manager.connect(ws, channel)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws, channel)
