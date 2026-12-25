import asyncio
from contextlib import asynccontextmanager

import fakeredis.aioredis
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from starlette.testclient import TestClient

from app.database import get_db
from app.events import start_pubsub_listener, stop_pubsub_listener
from app.models.base import Base
from app.models.user import User
from app.routers.articles import router as articles_router
from app.routers.comments import router as comments_router
from app.security import create_access_token, hash_password
from app.ws import router as ws_router

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

test_engine = create_async_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = async_sessionmaker(
    bind=test_engine, expire_on_commit=False, class_=AsyncSession
)


@asynccontextmanager
async def _test_lifespan(app: FastAPI):
    task = await start_pubsub_listener()
    yield
    await stop_pubsub_listener(task)


test_app = FastAPI(lifespan=_test_lifespan)
test_app.include_router(ws_router)
test_app.include_router(articles_router, prefix="/api/v1")
test_app.include_router(comments_router, prefix="/api/v1")


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    async def _create():
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    yield
    async def _drop():
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    asyncio.run(_drop())


@pytest.fixture(scope="session")
def admin_user():
    async def _create():
        async with TestingSessionLocal() as session:
            admin = User(
                email="admin@example.com",
                name="Admin",
                hashed_password=hash_password("admin12345"),
                is_active=True,
                is_superuser=True,
            )
            session.add(admin)
            await session.commit()
            await session.refresh(admin)
            return admin

    return asyncio.run(_create())


@pytest.fixture(scope="session")
def regular_user():
    async def _create():
        async with TestingSessionLocal() as session:
            user = User(
                email="user@example.com",
                name="User",
                hashed_password=hash_password("user12345"),
                is_active=True,
                is_superuser=False,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            return user

    return asyncio.run(_create())


@pytest.fixture
def regular_token(regular_user):
    return create_access_token(regular_user.id)


@pytest.fixture
def mock_redis(monkeypatch):
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.cache.redis_client", fake_redis)


@pytest.fixture
def client(mock_redis, admin_user, regular_user):
    async def override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    test_app.dependency_overrides[get_db] = override_get_db
    with TestClient(test_app) as tc:
        yield tc
    test_app.dependency_overrides.clear()


def test_pubsub_listener_delivers_to_ws_client(client, regular_token):
    headers = {"Authorization": f"Bearer {regular_token}"}

    r = client.post(
        "/api/v1/articles/",
        json={"title": "Test Article", "content": "body"},
        headers=headers,
    )
    assert r.status_code == 201
    article_id = r.json()["id"]

    with client.websocket_connect(
        f"/ws/article/{article_id}?token={regular_token}"
    ) as ws:
        r = client.post(
            f"/api/v1/articles/{article_id}/like",
            headers=headers,
        )
        assert r.status_code == 200

        received = ws.receive_json()
        assert received["type"] == "like_added"
        assert received["data"]["target_id"] == article_id


def test_comment_created_delivers_to_ws_client(client, regular_token):
    headers = {"Authorization": f"Bearer {regular_token}"}

    r = client.post(
        "/api/v1/articles/",
        json={"title": "Test Article", "content": "body"},
        headers=headers,
    )
    assert r.status_code == 201
    article_id = r.json()["id"]

    with client.websocket_connect(
        f"/ws/article/{article_id}?token={regular_token}"
    ) as ws:
        r = client.post(
            "/api/v1/comments/",
            json={"text": "Nice article!", "article_id": article_id},
            headers=headers,
        )
        assert r.status_code == 201

        received = ws.receive_json()
        assert received["type"] == "comment_created"
        assert received["data"]["text"] == "Nice article!"
        assert received["data"]["article_id"] == article_id


def test_channel_isolation(client, regular_token):
    headers = {"Authorization": f"Bearer {regular_token}"}

    r1 = client.post(
        "/api/v1/articles/",
        json={"title": "Article 1", "content": "body"},
        headers=headers,
    )
    assert r1.status_code == 201
    article_id_1 = r1.json()["id"]

    r2 = client.post(
        "/api/v1/articles/",
        json={"title": "Article 2", "content": "body"},
        headers=headers,
    )
    assert r2.status_code == 201
    article_id_2 = r2.json()["id"]

    with client.websocket_connect(
        f"/ws/article/{article_id_1}?token={regular_token}"
    ) as ws1:
        with client.websocket_connect(
            f"/ws/article/{article_id_2}?token={regular_token}"
        ):
            r = client.post(
                f"/api/v1/articles/{article_id_1}/like",
                headers=headers,
            )
            assert r.status_code == 200

            # ws1 должен получить like_added для своей статьи
            received = ws1.receive_json()
            assert received["type"] == "like_added"
            assert received["data"]["target_id"] == article_id_1

            # Проверяем изоляцию каналов через manager.channels:
            # каждый канал содержит ровно одного клиента
            from app.ws import manager

            assert f"article:{article_id_1}" in manager.channels
            assert f"article:{article_id_2}" in manager.channels
            assert len(manager.channels[f"article:{article_id_1}"]) == 1
            assert len(manager.channels[f"article:{article_id_2}"]) == 1


def test_listener_stops_cleanly(mock_redis):
    async def _test():
        task = await start_pubsub_listener()
        assert task is not None
        await stop_pubsub_listener(task)
        assert task.cancelled()
        await stop_pubsub_listener(None)

    asyncio.run(_test())
