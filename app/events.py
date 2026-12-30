import asyncio
import json
import logging

from app import cache
from app.ws import build_event, manager

logger = logging.getLogger(__name__)


async def publish_event(channel: str, event_type: str, data: dict) -> None:
    """Публикует событие в Redis Pub/Sub по каналу ws:{channel}."""
    event = build_event(event_type, data)
    try:
        await cache.redis_client.publish(f"ws:{channel}", json.dumps(event))
    except Exception:
        logger.warning("Redis publish failed for channel %s", channel, exc_info=True)


async def start_pubsub_listener() -> asyncio.Task | None:
    """Запускает фоновую задачу прослушивания Redis Pub/Sub."""
    pubsub = None
    try:
        pubsub = cache.redis_client.pubsub()
        await pubsub.psubscribe("ws:*")
        task = asyncio.create_task(_listen(pubsub))
        task._pubsub = pubsub  # type: ignore[attr-defined]
        return task
    except Exception:
        logger.warning("Redis pubsub listener failed to start", exc_info=True)
        if pubsub is not None:
            try:
                await pubsub.aclose()
            except Exception:
                logger.exception("PubSub close error")
        return None


async def _listen(pubsub) -> None:
    """Слушает сообщения из Redis Pub/Sub и рассылает их через WebSocket."""
    try:
        async for message in pubsub.listen():
            if message["type"] == "pmessage":
                channel = message["channel"]
                if isinstance(channel, bytes):
                    channel = channel.decode()
                channel_key = channel.removeprefix("ws:")
                event = json.loads(message["data"])
                await manager.broadcast(channel_key, event)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("PubSub listener error")
    finally:
        try:
            await pubsub.aclose()
        except Exception:
            logger.exception("PubSub close error")
        try:
            pubsub._closed = True
        except Exception:
            pass


async def stop_pubsub_listener(task: asyncio.Task | None) -> None:
    """Останавливает задачу прослушивания Redis Pub/Sub."""
    if task is None:
        return
    if getattr(task, "_stopped", False):
        return
    pubsub = getattr(task, "_pubsub", None)
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass
    if pubsub is not None and not getattr(pubsub, "_closed", False):
        try:
            await pubsub.aclose()
        except Exception:
            logger.exception("PubSub close error")
        try:
            pubsub._closed = True
        except Exception:
            pass
    try:
        task._stopped = True
    except Exception:
        pass
