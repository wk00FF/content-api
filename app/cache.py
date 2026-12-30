import logging

import redis.asyncio as redis

from app.config import settings

logger = logging.getLogger(__name__)

redis_client = redis.from_url(settings.redis_url, decode_responses=True)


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
