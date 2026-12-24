import fakeredis.aioredis
import pytest
from fastapi import APIRouter, Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import get_db
from app.dependencies import get_current_user
from app.main import app
from app.models.base import Base
from app.models.user import User
from app.security import create_access_token, hash_password

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)


@pytest.fixture(autouse=True)
def mock_redis(monkeypatch):
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.cache.redis_client", fake_redis)


@event.listens_for(test_engine.sync_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
async def setup_database():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def test_session():
    async with TestingSessionLocal() as session:
        yield session
        await session.rollback()
        for table in reversed(Base.metadata.sorted_tables):
            await session.execute(table.delete())
        await session.commit()
        await session.close()


@pytest.fixture
async def admin_user(test_session: AsyncSession) -> User:
    admin = User(
        email="admin@example.com",
        name="Admin",
        hashed_password=hash_password("admin12345"),
        is_active=True,
        is_superuser=True,
    )
    test_session.add(admin)
    await test_session.commit()
    await test_session.refresh(admin)
    return admin


@pytest.fixture
async def regular_user(test_session: AsyncSession) -> User:
    user = User(
        email="user@example.com",
        name="User",
        hashed_password=hash_password("user12345"),
        is_active=True,
        is_superuser=False,
    )
    test_session.add(user)
    await test_session.commit()
    await test_session.refresh(user)
    return user


@pytest.fixture
async def regular_token(regular_user: User) -> str:
    return create_access_token(regular_user.id)


@pytest.fixture
async def admin_token(admin_user: User) -> str:
    return create_access_token(admin_user.id)


@pytest.fixture
async def client(test_session):
    async def override_get_db():
        try:
            yield test_session
        except Exception:
            await test_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db

    test_router = APIRouter(prefix="/auth", tags=["Test"])

    @test_router.get("/me")
    async def read_current_user(
        current_user: User = Depends(get_current_user),  # noqa: B008
    ) -> dict:
        return {"id": current_user.id, "email": current_user.email}

    app.include_router(test_router, prefix="/api/v1")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()
