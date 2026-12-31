import logging
import secrets

import redis.asyncio as redis

from app.config import settings

logger = logging.getLogger(__name__)

redis_client = redis.from_url(settings.redis_url, decode_responses=True)

WS_TICKET_PREFIX = "ws_ticket:"
WS_TICKET_TTL = 30


async def close_redis() -> None:
    """Закрывает глобальный Redis-клиент."""
    await redis_client.aclose()


async def get_cache(key: str) -> str | None:
    try:
        return await redis_client.get(key)
    except Exception as e:
        logger.warning(f"Redis unavailable: {e}")
        return None


async def set_cache(key: str, value: str, expire: int = 60) -> None:
    try:
        await redis_client.set(key, value, ex=expire)
    except Exception as e:
        logger.warning(f"Redis unavailable: {e}")


async def delete_cache(key: str) -> None:
    try:
        await redis_client.delete(key)
    except Exception as e:
        logger.warning(f"Redis unavailable: {e}")


async def delete_pattern(pattern: str) -> None:
    try:
        async for key in redis_client.scan_iter(match=pattern):
            await redis_client.delete(key)
    except Exception as e:
        logger.warning(f"Redis unavailable: {e}")


async def issue_ws_ticket(user_id: int, max_attempts: int = 5) -> str:
    """Выдаёт одноразовый WS-тикет, сохраняя его в Redis с TTL.

    Использует SET NX EX. При коллизии повторяет попытку.
    Ошибки Redis передаются вызывающему коду.
    """
    for _ in range(max_attempts):
        ticket = secrets.token_urlsafe(32)
        key = f"{WS_TICKET_PREFIX}{ticket}"
        result = await redis_client.set(key, user_id, ex=WS_TICKET_TTL, nx=True)
        if result:
            return ticket
    raise RuntimeError("Failed to issue unique ws ticket")


async def consume_ws_ticket(ticket: str) -> int | None:
    """Атомарно погашает тикет через GETDEL. Возвращает user_id или None.

    Ошибки Redis передаются вызывающему коду.
    """
    key = f"{WS_TICKET_PREFIX}{ticket}"
    value = await redis_client.getdel(key)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
