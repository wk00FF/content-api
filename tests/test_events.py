import asyncio
import json

import pytest
from httpx import AsyncClient

from app import cache
from app.events import publish_event


async def _get_pubsub_event(pubsub, timeout: float = 5.0) -> dict | None:
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            return None
        try:
            message = await asyncio.wait_for(
                pubsub.get_message(timeout=remaining), timeout=remaining
            )
        except TimeoutError:
            return None
        if message is None:
            continue
        if message["type"] == "pmessage":
            data = message["data"]
            if isinstance(data, (bytes, bytearray)):
                data = data.decode()
            return json.loads(data)
        # пропускаем psubscribe, subscribe и прочие служебные сообщения


@pytest.mark.asyncio
async def test_publish_event_puts_message_in_redis(client: AsyncClient) -> None:
    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe("ws:test")

    await publish_event("test", "ping", {"a": 1})

    event = await _get_pubsub_event(pubsub)
    assert event is not None
    assert event["type"] == "ping"
    assert event["data"] == {"a": 1}
    assert "event_id" in event
    assert "ts" in event


@pytest.mark.asyncio
async def test_article_created_publishes(client: AsyncClient, regular_token: str) -> None:
    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe("ws:articles")

    headers = {"Authorization": f"Bearer {regular_token}"}
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Hello", "content": "world"},
        headers=headers,
    )
    assert r.status_code == 201

    event = await _get_pubsub_event(pubsub)
    assert event is not None
    assert event["type"] == "article_created"
    assert event["data"]["title"] == "Hello"


@pytest.mark.asyncio
async def test_comment_created_publishes(
    client: AsyncClient, regular_token: str, regular_user
) -> None:
    # создаём статью
    headers = {"Authorization": f"Bearer {regular_token}"}
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Article for comment", "content": "body"},
        headers=headers,
    )
    assert r.status_code == 201
    article_id = r.json()["id"]

    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe(f"ws:article:{article_id}")

    r = await client.post(
        "/api/v1/comments/",
        json={"text": "Nice article!", "article_id": article_id},
        headers=headers,
    )
    assert r.status_code == 201

    event = await _get_pubsub_event(pubsub)
    assert event is not None
    assert event["type"] == "comment_created"
    assert event["data"]["text"] == "Nice article!"
    assert event["data"]["article_id"] == article_id


@pytest.mark.asyncio
async def test_like_article_publishes(
    client: AsyncClient, regular_token: str, regular_user
) -> None:
    headers = {"Authorization": f"Bearer {regular_token}"}
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Like me", "content": "body"},
        headers=headers,
    )
    assert r.status_code == 201
    article_id = r.json()["id"]

    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe("ws:articles")
    await pubsub.psubscribe(f"ws:article:{article_id}")

    r = await client.post(
        f"/api/v1/articles/{article_id}/like", headers=headers
    )
    assert r.status_code == 200

    # проверяем оба канала
    events = []
    for _ in range(2):
        event = await _get_pubsub_event(pubsub)
        if event is not None:
            events.append(event)

    assert len(events) == 2
    for event in events:
        assert event["type"] == "like_added"
        assert event["data"]["target_type"] == "article"
        assert event["data"]["target_id"] == article_id


@pytest.mark.asyncio
async def test_like_comment_publishes(
    client: AsyncClient, regular_token: str, regular_user
) -> None:
    headers = {"Authorization": f"Bearer {regular_token}"}
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Comment like", "content": "body"},
        headers=headers,
    )
    assert r.status_code == 201
    article_id = r.json()["id"]

    r = await client.post(
        "/api/v1/comments/",
        json={"text": "Comment text", "article_id": article_id},
        headers=headers,
    )
    assert r.status_code == 201
    comment_id = r.json()["id"]

    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe(f"ws:article:{article_id}")

    r = await client.post(
        f"/api/v1/comments/{comment_id}/like", headers=headers
    )
    assert r.status_code == 200

    event = await _get_pubsub_event(pubsub)
    assert event is not None
    assert event["type"] == "like_added"
    assert event["data"]["target_type"] == "comment"
    assert event["data"]["target_id"] == comment_id


@pytest.mark.asyncio
async def test_user_created_publishes(client: AsyncClient) -> None:
    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe("ws:users")

    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "newuser@example.com", "name": "New User", "password": "secret123"},
    )
    assert r.status_code == 201

    event = await _get_pubsub_event(pubsub)
    assert event is not None
    assert event["type"] == "user_created"
    assert event["data"]["email"] == "newuser@example.com"


@pytest.mark.asyncio
async def test_category_created_publishes(
    client: AsyncClient, admin_token: str
) -> None:
    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe("ws:categories")

    headers = {"Authorization": f"Bearer {admin_token}"}
    r = await client.post(
        "/api/v1/categories/",
        json={"name": "New Category"},
        headers=headers,
    )
    assert r.status_code == 201

    event = await _get_pubsub_event(pubsub)
    assert event is not None
    assert event["type"] == "category_created"
    assert event["data"]["name"] == "New Category"


@pytest.mark.asyncio
async def test_publish_event_survives_redis_failure(
    client: AsyncClient, regular_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing_publish(channel: str, message: str) -> None:
        raise RuntimeError("Redis is down")

    monkeypatch.setattr(cache.redis_client, "publish", failing_publish)

    headers = {"Authorization": f"Bearer {regular_token}"}
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Survive", "content": "body"},
        headers=headers,
    )
    assert r.status_code == 201


# --- Тесты закрытия Redis-ресурсов при shutdown ---


@pytest.mark.asyncio
async def test_close_redis_closes_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """close_redis должен вызвать aclose у глобального redis_client."""
    from app import cache

    closed = False
    original_aclose = cache.redis_client.aclose

    async def fake_aclose() -> None:
        nonlocal closed
        closed = True
        await original_aclose()

    monkeypatch.setattr(cache.redis_client, "aclose", fake_aclose)

    await cache.close_redis()
    assert closed is True


@pytest.mark.asyncio
async def test_stop_pubsub_listener_closes_pubsub(monkeypatch: pytest.MonkeyPatch) -> None:
    """После остановки listener PubSub-объект должен быть закрыт."""
    import app.events as events

    closed = False

    class FakePubSub:
        async def psubscribe(self, pattern: str) -> None:
            return None

        async def listen(self):
            if False:
                yield  # pragma: no cover - никогда не итерируется

        async def aclose(self) -> None:
            nonlocal closed
            closed = True

    def fake_pubsub():
        return FakePubSub()

    monkeypatch.setattr(events.cache.redis_client, "pubsub", fake_pubsub)

    task = await events.start_pubsub_listener()
    assert task is not None
    await events.stop_pubsub_listener(task)
    assert closed is True
    assert task.done()


@pytest.mark.asyncio
async def test_stop_pubsub_listener_closes_pubsub_on_listener_error(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """PubSub закрывается даже если прослушивание упало с ошибкой."""
    import app.events as events

    close_count = 0

    class FakePubSub:
        async def psubscribe(self, pattern: str) -> None:
            return None

        async def listen(self):
            raise RuntimeError("boom")
            yield  # pragma: no cover - никогда не итерируется

        async def aclose(self) -> None:
            nonlocal close_count
            close_count += 1

    def fake_pubsub():
        return FakePubSub()

    monkeypatch.setattr(events.cache.redis_client, "pubsub", fake_pubsub)

    task = await events.start_pubsub_listener()
    assert task is not None
    await asyncio.sleep(0.05)  # дать задаче упасть
    await events.stop_pubsub_listener(task)
    assert close_count == 1
    assert task.done()


@pytest.mark.asyncio
async def test_stop_pubsub_listener_no_double_close(monkeypatch: pytest.MonkeyPatch) -> None:
    """Повторная остановка не должна приводить к повторному закрытию."""
    import app.events as events

    close_count = 0

    class FakePubSub:
        async def psubscribe(self, pattern: str) -> None:
            return None

        async def listen(self):
            if False:
                yield  # pragma: no cover

        async def aclose(self) -> None:
            nonlocal close_count
            close_count += 1

    def fake_pubsub():
        return FakePubSub()

    monkeypatch.setattr(events.cache.redis_client, "pubsub", fake_pubsub)

    task = await events.start_pubsub_listener()
    assert task is not None
    await events.stop_pubsub_listener(task)
    await events.stop_pubsub_listener(task)  # повторная остановка same task
    assert close_count == 1


@pytest.mark.asyncio
async def test_pubsub_closed_on_subscribe_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """При ошибке psubscribe первый PubSub закрывается ровно один раз,

    а listener продолжает работу со следующей успешной попытки.
    """
    import app.events as events

    close_count = 0
    created = 0

    class FakePubSub:
        def __init__(self, idx: int) -> None:
            self.idx = idx

        async def psubscribe(self, pattern: str) -> None:
            if self.idx == 0:
                raise RuntimeError("subscribe failed")

        async def listen(self):
            # Первая попытка: слушатель сразу завершается (нет сообщений).
            if self.idx == 0:
                if False:
                    yield
                return
            # Вторая и последующие: блокируются, имитируя активное прослушивание.
            await asyncio.Event().wait()
            if False:
                yield

        async def aclose(self) -> None:
            nonlocal close_count
            close_count += 1

    def fake_pubsub():
        nonlocal created
        pubsub = FakePubSub(created)
        created += 1
        return pubsub

    monkeypatch.setattr(events.cache.redis_client, "pubsub", fake_pubsub)

    # Не используем реальные задержки при переподключении.
    original_sleep = events.asyncio.sleep

    async def noop_sleep(*_args, **_kwargs) -> None:
        await original_sleep(0)

    monkeypatch.setattr(events.asyncio, "sleep", noop_sleep)

    task = await events.start_pubsub_listener()
    assert task is not None
    # Дать listener выполнить первую неудачную и вторую успешную попытку.
    for _ in range(20):
        if created == 2:
            break
        await asyncio.sleep(0)
    assert close_count == 1
    assert created == 2  # первая неудачная и вторая успешная попытки
    assert not task.done()
    # Останавливаем listener, чтобы не оставлять фоновую задачу.
    await events.stop_pubsub_listener(task)
    assert task.done()


@pytest.mark.asyncio
async def test_reconnect_after_listen_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Первая ошибка чтения из listen() вызывает переподключение;

    второй PubSub успешно подписывается и передаёт сообщение.
    Первый PubSub закрыт ровно один раз.
    """
    import app.events as events
    from app import cache

    close_count = 0
    created = 0
    message_received = asyncio.Event()
    broadcast_calls: list[tuple[str, object]] = []

    class FakePubSub:
        def __init__(self, idx: int) -> None:
            self.idx = idx

        async def psubscribe(self, pattern: str) -> None:
            return None

        async def listen(self):
            if self.idx == 0:
                raise RuntimeError("read failed")
            yield {
                "type": "pmessage",
                "channel": "ws:articles",
                "data": json.dumps({"type": "article_created", "data": {"title": "Hello"}}),
            }
            # Блокируемся после первого сообщения, имитируя активное прослушивание.
            await asyncio.Event().wait()

        async def aclose(self) -> None:
            nonlocal close_count
            close_count += 1

    def fake_pubsub():
        nonlocal created
        pubsub = FakePubSub(created)
        created += 1
        return pubsub

    async def fake_broadcast(channel: str, message: object) -> None:
        broadcast_calls.append((channel, message))
        message_received.set()

    monkeypatch.setattr(cache.redis_client, "pubsub", fake_pubsub)
    monkeypatch.setattr(events.manager, "broadcast", fake_broadcast)
    original_sleep = events.asyncio.sleep

    async def noop_sleep(*_args, **_kwargs) -> None:
        await original_sleep(0)

    monkeypatch.setattr(events.asyncio, "sleep", noop_sleep)

    task = await events.start_pubsub_listener()
    assert task is not None
    await asyncio.wait_for(message_received.wait(), timeout=5.0)
    assert close_count == 1
    assert created == 2  # первая неудачная и вторая успешная попытки
    assert not task.done()
    assert len(broadcast_calls) == 1
    assert broadcast_calls[0][0] == "articles"
    await events.stop_pubsub_listener(task)
    assert task.done()


@pytest.mark.asyncio
async def test_cancel_during_reconnect_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    """Отмена задачи во время задержки переподключения завершает listener

    без создания новых PubSub.
    """
    import app.events as events
    from app import cache

    close_count = 0
    created = 0
    sleep_started = asyncio.Event()
    sleep_release = asyncio.Event()

    class FakePubSub:
        async def psubscribe(self, pattern: str) -> None:
            return None

        async def listen(self):
            raise RuntimeError("read failed")

        async def aclose(self) -> None:
            nonlocal close_count
            close_count += 1

    def fake_pubsub():
        nonlocal created
        pubsub = FakePubSub()
        created += 1
        return pubsub

    monkeypatch.setattr(cache.redis_client, "pubsub", fake_pubsub)
    original_sleep = events.asyncio.sleep

    async def noop_sleep(*_args, **_kwargs) -> None:
        sleep_started.set()
        await sleep_release.wait()

    monkeypatch.setattr(events.asyncio, "sleep", noop_sleep)

    task = await events.start_pubsub_listener()
    assert task is not None
    # Дождаться входа listener в задержку переподключения.
    await asyncio.wait_for(sleep_started.wait(), timeout=5.0)
    # Отменить задачу, пока она в задержке.
    await events.stop_pubsub_listener(task)
    sleep_release.set()
    assert task.done()
    assert created == 1  # новых PubSub не создавалось после отмены
    assert close_count == 1


@pytest.mark.asyncio
async def test_broadcast_error_does_not_stop_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ошибка manager.broadcast() не останавливает прослушивание

    и не вызывает ненужного переподключения Redis.
    """
    import app.events as events
    from app import cache

    close_count = 0
    created = 0
    second_received = asyncio.Event()
    broadcast_calls: list[tuple[str, object]] = []
    call_count = 0

    class FakePubSub:
        async def psubscribe(self, pattern: str) -> None:
            return None

        async def listen(self):
            yield {
                "type": "pmessage",
                "channel": "ws:articles",
                "data": json.dumps({"type": "article_created", "data": {"title": "First"}}),
            }
            yield {
                "type": "pmessage",
                "channel": "ws:articles",
                "data": json.dumps({"type": "article_created", "data": {"title": "Second"}}),
            }
            # Блокируемся после обработки сообщений.
            await asyncio.Event().wait()

        async def aclose(self) -> None:
            nonlocal close_count
            close_count += 1

    def fake_pubsub():
        nonlocal created
        pubsub = FakePubSub()
        created += 1
        return pubsub

    async def fake_broadcast(channel: str, message: object) -> None:
        nonlocal call_count
        call_count += 1
        broadcast_calls.append((channel, message))
        if call_count == 1:
            raise RuntimeError("broadcast failed")
        second_received.set()

    monkeypatch.setattr(cache.redis_client, "pubsub", fake_pubsub)
    monkeypatch.setattr(events.manager, "broadcast", fake_broadcast)
    original_sleep = events.asyncio.sleep

    async def noop_sleep(*_args, **_kwargs) -> None:
        await original_sleep(0)

    monkeypatch.setattr(events.asyncio, "sleep", noop_sleep)

    task = await events.start_pubsub_listener()
    assert task is not None
    await asyncio.wait_for(second_received.wait(), timeout=5.0)
    assert not task.done()
    assert created == 1  # нет переподключения из-за ошибки broadcast
    assert close_count == 0
    assert len(broadcast_calls) == 2
    await events.stop_pubsub_listener(task)
    assert task.done()


@pytest.mark.asyncio
async def test_lifespan_closes_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lifespan приложения должен закрыть redis_client при завершении.

    Изолировано от реальной БД и Redis: подменены session factory,
    create_admin_if_not_exists и engine.dispose.
    """
    from fastapi import FastAPI

    from app import main

    closed = False

    async def fake_close_redis() -> None:
        nonlocal closed
        closed = True

    monkeypatch.setattr(main, "close_redis", fake_close_redis)

    class FakeEngine:
        async def dispose(self) -> None:
            return None

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class FakeSessionFactory:
        def __call__(self):
            return FakeSession()

    monkeypatch.setattr(main, "AsyncSessionLocal", FakeSessionFactory())
    async def fake_create_admin(*a, **k):
        return None

    monkeypatch.setattr(main, "create_admin_if_not_exists", fake_create_admin)
    monkeypatch.setattr(main, "engine", FakeEngine())

    async with main.lifespan(FastAPI()):
        pass

    assert closed is True
