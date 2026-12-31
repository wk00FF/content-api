import asyncio
import fakeredis.aioredis
import pytest

from app.cache import consume_ws_ticket, issue_ws_ticket
from app.models.user import User
from app.security import hash_password


@pytest.mark.asyncio
async def test_issue_and_consume_ticket(monkeypatch):
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.cache.redis_client", fake)
    tid = await issue_ws_ticket(42)
    assert isinstance(tid, str)
    uid = await consume_ws_ticket(tid)
    assert uid == 42
    assert await consume_ws_ticket(tid) is None


@pytest.mark.asyncio
async def test_consume_atomicity(monkeypatch):
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.cache.redis_client", fake)
    tid = await issue_ws_ticket(7)
    r1, r2 = await asyncio.gather(consume_ws_ticket(tid), consume_ws_ticket(tid))
    assert (r1, r2) == (7, None) or (r1, r2) == (None, 7)


@pytest.mark.asyncio
async def test_consume_expired_ticket_returns_none(monkeypatch):
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.cache.redis_client", fake)
    tid = await issue_ws_ticket(9)
    key = f"ws_ticket:{tid}"
    await fake.expire(key, 0)
    assert await consume_ws_ticket(tid) is None