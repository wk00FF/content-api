import redis.asyncio as redis

from app.config import settings

redis_client = redis.from_url(settings.redis_url, decode_responses=True)


async def get_cache(key: str) -> str | None:
    return await redis_client.get(key)


async def set_cache(key: str, value: str, expire: int = 60) -> None:
    await redis_client.set(key, value, ex=expire)


async def delete_cache(key: str) -> None:
    await redis_client.delete(key)


async def delete_pattern(pattern: str) -> None:
    async for key in redis_client.scan_iter(match=pattern):
        await redis_client.delete(key)
