import asyncio
from collections.abc import Callable
from typing import Any

import pytest

from app.ws import ConnectionManager, build_event


class FakeWebSocket:
    def __init__(self) -> None:
        self.accepted = False
        self.closed_code: int | None = None
        self.sent: list[dict] = []
        self.on_send: Callable[[], Any] | None = None

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)
        if self.on_send is not None:
            await self.on_send()
        await asyncio.sleep(0)

    async def close(self, code: int = 1000) -> None:
        self.closed_code = code


@pytest.fixture
def manager() -> ConnectionManager:
    return ConnectionManager()


@pytest.fixture
def ws1() -> FakeWebSocket:
    return FakeWebSocket()


@pytest.fixture
def ws2() -> FakeWebSocket:
    return FakeWebSocket()


@pytest.fixture
def ws3() -> FakeWebSocket:
    return FakeWebSocket()


@pytest.mark.asyncio
async def test_connect_adds_to_channel(manager: ConnectionManager, ws1: FakeWebSocket) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    assert ws1.accepted
    assert ws1 in manager.channels["channel1"]


@pytest.mark.asyncio
async def test_connect_creates_channel(manager: ConnectionManager, ws1: FakeWebSocket) -> None:
    await manager.connect(ws1, "new_channel")  # type: ignore[arg-type]
    assert "new_channel" in manager.channels


@pytest.mark.asyncio
async def test_disconnect_removes_from_channel(
    manager: ConnectionManager, ws1: FakeWebSocket
) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    manager.disconnect(ws1, "channel1")  # type: ignore[arg-type]
    assert ws1 not in manager.channels.get("channel1", set())
    assert "channel1" not in manager.channels


@pytest.mark.asyncio
async def test_disconnect_cleans_empty_channel(
    manager: ConnectionManager, ws1: FakeWebSocket
) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    manager.disconnect(ws1, "channel1")  # type: ignore[arg-type]
    assert manager.channels == {}


@pytest.mark.asyncio
async def test_disconnect_nonexistent_channel(
    manager: ConnectionManager, ws1: FakeWebSocket
) -> None:
    manager.disconnect(ws1, "no_channel")  # type: ignore[arg-type]
    assert manager.channels == {}


@pytest.mark.asyncio
async def test_broadcast_sends_to_all_in_channel(
    manager: ConnectionManager, ws1: FakeWebSocket, ws2: FakeWebSocket
) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    await manager.connect(ws2, "channel1")  # type: ignore[arg-type]
    message = {"type": "test", "data": {}}
    await manager.broadcast("channel1", message)
    assert ws1.sent == [message]
    assert ws2.sent == [message]


@pytest.mark.asyncio
async def test_broadcast_not_sent_to_other_channel(
    manager: ConnectionManager, ws1: FakeWebSocket, ws2: FakeWebSocket
) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    await manager.connect(ws2, "channel2")  # type: ignore[arg-type]
    message = {"type": "test", "data": {}}
    await manager.broadcast("channel1", message)
    assert ws1.sent == [message]
    assert ws2.sent == []


@pytest.mark.asyncio
async def test_broadcast_removes_dead_connection(
    manager: ConnectionManager, ws1: FakeWebSocket, ws2: FakeWebSocket
) -> None:
    async def boom(_data: dict) -> None:
        raise RuntimeError("dead")

    ws2.send_json = boom  # type: ignore[assignment]
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    await manager.connect(ws2, "channel1")  # type: ignore[arg-type]
    await manager.broadcast("channel1", {"type": "test", "data": {}})
    assert ws1 in manager.channels["channel1"]
    assert ws2 not in manager.channels["channel1"]


@pytest.mark.asyncio
async def test_broadcast_no_runtime_error_on_concurrent_connect(
    manager: ConnectionManager, ws1: FakeWebSocket, ws2: FakeWebSocket
) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    await manager.connect(ws2, "channel1")  # type: ignore[arg-type]

    async def connect_during_send(_data: dict) -> None:
        ws3 = FakeWebSocket()
        await manager.connect(ws3, "channel1")  # type: ignore[arg-type]

    ws2.send_json = connect_during_send  # type: ignore[assignment]

    await manager.broadcast("channel1", {"type": "test", "data": {}})


@pytest.mark.asyncio
async def test_broadcast_no_runtime_error_on_concurrent_disconnect(
    manager: ConnectionManager, ws1: FakeWebSocket, ws2: FakeWebSocket
) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]
    await manager.connect(ws2, "channel1")  # type: ignore[arg-type]

    async def disconnect_during_send(_data: dict) -> None:
        manager.disconnect(ws1, "channel1")  # type: ignore[arg-type]

    ws2.on_send = disconnect_during_send  # type: ignore[assignment]

    await manager.broadcast("channel1", {"type": "test", "data": {}})


@pytest.mark.asyncio
async def test_broadcast_last_socket_disconnect_removes_channel(
    manager: ConnectionManager, ws1: FakeWebSocket
) -> None:
    await manager.connect(ws1, "channel1")  # type: ignore[arg-type]

    async def disconnect_self(_data: dict) -> None:
        manager.disconnect(ws1, "channel1")  # type: ignore[arg-type]

    ws1.on_send = disconnect_self  # type: ignore[assignment]

    await manager.broadcast("channel1", {"type": "test", "data": {}})
    assert manager.channels == {}


def test_build_event() -> None:
    event = build_event("article.created", {"id": 1})
    assert event["type"] == "article.created"
    assert event["data"] == {"id": 1}
    assert "event_id" in event
    assert "ts" in event
