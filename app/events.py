import asyncio
import json
import logging

from app import cache
from app.ws import build_event, manager

logger = logging.getLogger(__name__)

# Пауза между попытками переподключения. В тестах подменяется на 0.
RECONNECT_DELAY = 1.0


async def publish_event(channel: str, event_type: str, data: dict) -> None:
    """Публикует событие в Redis Pub/Sub по каналу ws:{channel}."""
    event = build_event(event_type, data)
    try:
        await cache.redis_client.publish(f"ws:{channel}", json.dumps(event))
    except Exception:
        logger.warning("Redis publish failed for channel %s", channel, exc_info=True)


async def _close_pubsub(pubsub) -> None:
    """Идемпотентно закрывает PubSub и помечает его закрытым."""
    if pubsub is None:
        return
    if getattr(pubsub, "_listener_closed", False):
        return
    try:
        await pubsub.aclose()
    except Exception:
        logger.exception("PubSub close error")
    try:
        pubsub._listener_closed = True
    except Exception:
        pass


async def start_pubsub_listener() -> asyncio.Task:
    """Запускает фоновую задачу прослушивания Redis Pub/Sub."""
    return asyncio.create_task(_listen())


async def _listen() -> None:
    """Слушает сообщения из Redis Pub/Sub и рассылает их через WebSocket.

    Создание PubSub и подписка на ``ws:*`` выполняются внутри цикла
    переподключения. При любой ошибке создания PubSub, подписки или чтения
    сообщений ошибка логируется, текущий PubSub закрывается, выполняется
    пауза и попытка повторяется с новым PubSub. Если ``listen()``
    завершился штатно — тоже закрываем PubSub и переподключаемся.

    ``asyncio.CancelledError`` немедленно завершает listener без
    повторного подключения. Ошибки ``manager.broadcast()`` логируются
    отдельно и не приводят ни к остановке, ни к переподключению Redis.
    """
    while True:
        pubsub = None
        try:
            pubsub = cache.redis_client.pubsub()
            current_task = asyncio.current_task()
            if current_task is not None:
                current_task._pubsub = pubsub  # type: ignore[attr-defined]
            await pubsub.psubscribe("ws:*")
            try:
                async for message in pubsub.listen():
                    if message["type"] != "pmessage":
                        continue
                    channel = message["channel"]
                    if isinstance(channel, bytes):
                        channel = channel.decode()
                    channel_key = channel.removeprefix("ws:")
                    try:
                        event = json.loads(message["data"])
                    except Exception:
                        logger.exception("Failed to decode pubsub message")
                        continue
                    try:
                        await manager.broadcast(channel_key, event)
                    except Exception:
                        # Ошибка broadcast не должна останавливать listener
                        # или вызывать ненужное переподключение Redis.
                        logger.exception("Broadcast failed")
            finally:
                # Штатное завершение listen() или ошибка чтения —
                # закрываем PubSub и уходим на переподключение.
                await _close_pubsub(pubsub)
                pubsub = None
        except asyncio.CancelledError:
            # Отмена: закрываем текущий PubSub и завершаем немедленно.
            await _close_pubsub(pubsub)
            raise
        except Exception:
            logger.exception("PubSub listener error")
            await _close_pubsub(pubsub)
        # Переподключение: после любой ошибки или штатного завершения.
        await asyncio.sleep(RECONNECT_DELAY)


async def stop_pubsub_listener(task: asyncio.Task | None) -> None:
    """Останавливает задачу прослушивания Redis Pub/Sub.

    Отменяет задачу и гарантирует ровно одно закрытие текущего PubSub
    (повторная остановка не закрывает повторно).
    """
    if task is None:
        return
    if getattr(task, "_stopped", False):
        return
    # Дать задаче шанс создать PubSub, прежде чем отменять.
    for _ in range(5):
        if task.done() or getattr(task, "_pubsub", None) is not None:
            break
        await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass
    await _close_pubsub(getattr(task, "_pubsub", None))
    try:
        task._stopped = True  # type: ignore[attr-defined]
    except Exception:
        pass
