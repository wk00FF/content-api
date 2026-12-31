import asyncio
from contextlib import asynccontextmanager

import fakeredis.aioredis
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from app.cache import issue_ws_ticket
from app.database import get_db
from app.models.base import Base
from app.models.user import User
from app.security import create_access_token, hash_password
from app.ws import build_event, manager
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
    yield


test_app = FastAPI(lifespan=_test_lifespan)
test_app.include_router(ws_router)


@pytest.fixture(autouse=True)
def mock_redis(monkeypatch):
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.cache.redis_client", fake)
    return fake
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
def admin_ticket(admin_user, mock_redis):
    return asyncio.run(issue_ws_ticket(admin_user.id))


@pytest.fixture
def regular_ticket(regular_user, mock_redis):
    return asyncio.run(issue_ws_ticket(regular_user.id))


@pytest.fixture
def client(admin_user, regular_user):
    async def override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    test_app.dependency_overrides[get_db] = override_get_db
    with TestClient(test_app) as tc:
        yield tc
    test_app.dependency_overrides.clear()


def _expect_close_1008(client, url: str) -> None:
    try:
        with client.websocket_connect(url) as ws:
            ws.receive_json()
    except WebSocketDisconnect as exc:
        assert exc.code == 1008, f"expected 1008, got {exc.code}"
    else:
        raise AssertionError("expected WebSocketDisconnect with code 1008")


def test_ws_article_without_token(client):
    with client.websocket_connect("/ws/article/1") as ws:
        ws.close()


def test_ws_article_with_valid_token(client, regular_token):
    with client.websocket_connect(f"/ws/article/1?token={regular_token}") as ws:
        ws.close()


def test_ws_article_with_invalid_token(client):
    _expect_close_1008(client, "/ws/article/1?token=invalid-token")


def test_ws_users_without_ticket(client):
    _expect_close_1008(client, "/ws/users")


def test_ws_users_with_regular_jwt(client, regular_token):
    _expect_close_1008(client, f"/ws/users?ticket={regular_token}")


def test_ws_users_with_invalid_ticket(client):
    _expect_close_1008(client, "/ws/users?ticket=invalid-ticket")


def test_ws_users_with_regular_user_ticket(client, regular_ticket):
    _expect_close_1008(client, f"/ws/users?ticket={regular_ticket}")


def test_ws_users_with_admin_ticket(client, admin_ticket):
    with client.websocket_connect(f"/ws/users?ticket={admin_ticket}") as ws:
        ws.close()


def test_ws_users_reused_ticket(client, admin_ticket):
    with client.websocket_connect(f"/ws/users?ticket={admin_ticket}") as ws:
        ws.close()
    _expect_close_1008(client, f"/ws/users?ticket={admin_ticket}")


def test_ws_users_inactive_admin_ticket(client, admin_user, mock_redis):
    async def _deactivate() -> None:
        async with TestingSessionLocal() as session:
            admin = await session.get(User, admin_user.id)
            assert admin is not None
            admin.is_active = False
            session.add(admin)
            await session.commit()

    async def _reactivate() -> None:
        async with TestingSessionLocal() as session:
            admin = await session.get(User, admin_user.id)
            assert admin is not None
            admin.is_active = True
            session.add(admin)
            await session.commit()

    asyncio.run(_deactivate())
    try:
        ticket = asyncio.run(issue_ws_ticket(admin_user.id))
        _expect_close_1008(client, f"/ws/users?ticket={ticket}")
    finally:
        asyncio.run(_reactivate())


def test_ws_users_deleted_admin_ticket(client, mock_redis):
    async def _create_temp_admin() -> int:
        async with TestingSessionLocal() as session:
            temp = User(
                email="temp-admin@example.com",
                name="Temp Admin",
                hashed_password=hash_password("temp12345"),
                is_active=True,
                is_superuser=True,
            )
            session.add(temp)
            await session.commit()
            await session.refresh(temp)
            return temp.id

    async def _delete_admin(admin_id: int) -> None:
        async with TestingSessionLocal() as session:
            admin = await session.get(User, admin_id)
            await session.delete(admin)
            await session.commit()

    admin_id = asyncio.run(_create_temp_admin())
    ticket = asyncio.run(issue_ws_ticket(admin_id))
    asyncio.run(_delete_admin(admin_id))
    _expect_close_1008(client, f"/ws/users?ticket={ticket}")


def test_ws_users_expired_ticket(client, admin_user, mock_redis):
    async def _expire() -> None:
        ticket = await issue_ws_ticket(admin_user.id)
        await mock_redis.set(f"ws_ticket:{ticket}", admin_user.id)
        await mock_redis.expire(f"ws_ticket:{ticket}", 0)

    ticket = asyncio.run(_expire())
    _expect_close_1008(client, f"/ws/users?ticket={ticket}")


def test_ws_users_redis_error_rejects(client, admin_ticket, mock_redis, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("redis down")

    monkeypatch.setattr(mock_redis, "getdel", boom)
    _expect_close_1008(client, f"/ws/users?ticket={admin_ticket}")




def test_ws_cleanup_on_arbitrary_exception(client, monkeypatch):
    from app.ws import manager

    async def _raise(self) -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr(WebSocket, "receive_text", _raise)

    with pytest.raises(RuntimeError):
        with client.websocket_connect("/ws/articles") as ws:
            ws.receive_text()

    assert "articles" not in manager.channels


@pytest.mark.asyncio
async def test_ws_cleanup_on_cancellation():
    from app.ws import manager, ws_articles

    class FakeWS:
        def __init__(self) -> None:
            self.accepted = False
            self.event = asyncio.Event()

        async def accept(self) -> None:
            self.accepted = True

        async def receive_text(self) -> str:
            await self.event.wait()
            return ""

        async def close(self, code: int = 1000) -> None:
            pass

    ws = FakeWS()
    async with TestingSessionLocal() as session:
        task = asyncio.create_task(ws_articles(ws, db=session))
        for _ in range(100):
            if "articles" in manager.channels:
                break
            await asyncio.sleep(0)
        assert "articles" in manager.channels
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert "articles" not in manager.channels


def test_ws_cleanup_last_connection_channel_absent(client):
    from app.ws import manager

    with client.websocket_connect("/ws/articles") as ws:
        ws.close()

    assert "articles" not in manager.channels


def test_ws_cleanup_users_admin_on_arbitrary_exception(client, admin_ticket, monkeypatch):
    from app.ws import manager

    async def _raise(self) -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr(WebSocket, "receive_text", _raise)

    with client.websocket_connect(f"/ws/users?ticket={admin_ticket}") as ws:
        try:
            ws.receive_text()
        except (RuntimeError, WebSocketDisconnect):
            pass

    assert "users" not in manager.channels


def test_ws_broadcast_reaches_client(client):
    with client.websocket_connect("/ws/article/1") as ws:
        event = build_event("article.created", {"id": 1})
        asyncio.run(manager.broadcast("article:1", event))
        received = ws.receive_json()
        assert received == event