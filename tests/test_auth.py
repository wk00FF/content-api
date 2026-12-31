import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.user import User


async def _register(client: AsyncClient, email: str, password: str = "secret123") -> dict:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "name": "Test User", "password": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _login(client: AsyncClient, email: str, password: str = "secret123") -> dict:
    response = await client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _deactivate(test_session, email: str) -> None:
    user = await test_session.scalar(select(User).where(User.email == email))
    assert user is not None
    user.is_active = False
    await test_session.commit()


async def test_register_returns_user_without_password(client: AsyncClient) -> None:
    data = await _register(client, "alice@example.com")

    assert data["email"] == "alice@example.com"
    assert data["name"] == "Test User"
    assert data["is_active"] is True
    assert data["is_superuser"] is False
    assert "hashed_password" not in data
    assert "password" not in data


async def test_register_duplicate_email_returns_409(client: AsyncClient) -> None:
    await _register(client, "dup@example.com")

    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.com", "name": "Other", "password": "secret123"},
    )

    assert response.status_code == 409


async def test_register_invalid_email_returns_422(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "name": "Test", "password": "secret123"},
    )

    assert response.status_code == 422


async def test_register_short_password_returns_422(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "short@example.com", "name": "Test", "password": "short"},
    )

    assert response.status_code == 422


async def test_login_returns_tokens(client: AsyncClient) -> None:
    await _register(client, "login@example.com")

    data = await _login(client, "login@example.com")

    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["access_token"] != data["refresh_token"]


async def test_login_wrong_password_returns_401(client: AsyncClient) -> None:
    await _register(client, "wrongpass@example.com")

    response = await client.post(
        "/api/v1/auth/login",
        data={"username": "wrongpass@example.com", "password": "wrongpass"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_login_unknown_email_returns_401(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/login",
        data={"username": "nobody@example.com", "password": "secret123"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_login_inactive_user_returns_401(client: AsyncClient, test_session) -> None:
    await _register(client, "inactive@example.com")
    await _deactivate(test_session, "inactive@example.com")

    response = await client.post(
        "/api/v1/auth/login",
        data={"username": "inactive@example.com", "password": "secret123"},
    )

    assert response.status_code == 401


async def test_refresh_returns_new_tokens(client: AsyncClient) -> None:
    await _register(client, "refresh@example.com")
    tokens = await _login(client, "refresh@example.com")

    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["refresh_token"]

    # новый access-токен должен работать как обычный
    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "refresh@example.com"

    # новый refresh-токен тоже должен быть валидным
    again = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": data["refresh_token"]},
    )
    assert again.status_code == 200, again.text


async def test_refresh_with_access_token_returns_401(client: AsyncClient) -> None:
    await _register(client, "wrongtype@example.com")
    tokens = await _login(client, "wrongtype@example.com")

    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["access_token"]},
    )

    assert response.status_code == 401


async def test_refresh_with_garbage_returns_401(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": "not-a-token"},
    )

    assert response.status_code == 401


async def test_refresh_inactive_user_returns_401(client: AsyncClient, test_session) -> None:
    await _register(client, "inactive-refresh@example.com")
    tokens = await _login(client, "inactive-refresh@example.com")
    await _deactivate(test_session, "inactive-refresh@example.com")

    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )

    assert response.status_code == 401


@pytest.mark.parametrize("token", ["", "abc", "a.b.c"])
async def test_refresh_malformed_tokens_return_401(client: AsyncClient, token: str) -> None:
    response = await client.post("/api/v1/auth/refresh", json={"refresh_token": token})
    assert response.status_code == 401


async def test_current_user_requires_token(client: AsyncClient) -> None:
    await _register(client, "me@example.com")
    tokens = await _login(client, "me@example.com")

    response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "me@example.com"


async def test_ws_ticket_admin_returns_ticket_and_expires_in(client, admin_token) -> None:
    response = await client.post(
        "/api/v1/auth/ws-ticket",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["expires_in"] == 30
    assert isinstance(data["ticket"], str) and data["ticket"]


async def test_ws_ticket_regular_user_forbidden(client, regular_token) -> None:
    response = await client.post(
        "/api/v1/auth/ws-ticket",
        headers={"Authorization": f"Bearer {regular_token}"},
    )
    assert response.status_code == 403


async def test_ws_ticket_unauthenticated_forbidden(client) -> None:
    response = await client.post("/api/v1/auth/ws-ticket")
    assert response.status_code == 401


async def test_ws_ticket_redis_error_returns_503(client, admin_token, monkeypatch) -> None:
    from app import cache as cache_module

    async def boom(*args, **kwargs):
        raise RuntimeError("redis down")

    monkeypatch.setattr(cache_module.redis_client, "set", boom)

    response = await client.post(
        "/api/v1/auth/ws-ticket",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 503