import pytest
from httpx import AsyncClient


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


def _auth_headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def _upload_avatar(client: AsyncClient, email: str) -> str:
    tokens = await _login(client, email)
    response = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("avatar.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        headers=_auth_headers(tokens),
    )
    assert response.status_code == 200, response.text
    avatar_url = response.json()["avatar_url"]
    assert avatar_url is not None
    return avatar_url


async def _create_article(client: AsyncClient, email: str, title: str) -> int:
    tokens = await _login(client, email)
    response = await client.post(
        "/api/v1/articles/",
        json={"title": title},
        headers=_auth_headers(tokens),
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_get_me_without_token_returns_401(client: AsyncClient) -> None:
    response = await client.get("/api/v1/users/me")

    assert response.status_code == 401


async def test_get_me_with_token_returns_current_user(client: AsyncClient) -> None:
    await _register(client, "me@example.com")
    tokens = await _login(client, "me@example.com")

    response = await client.get("/api/v1/users/me", headers=_auth_headers(tokens))

    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "me@example.com"
    assert data["name"] == "Test User"
    assert data["is_active"] is True
    assert data["is_superuser"] is False


async def test_put_me_updates_name(client: AsyncClient) -> None:
    await _register(client, "rename@example.com")
    tokens = await _login(client, "rename@example.com")

    response = await client.put(
        "/api/v1/users/me",
        json={"name": "New Name"},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["name"] == "New Name"
    assert data["email"] == "rename@example.com"

    after = await client.get("/api/v1/users/me", headers=_auth_headers(tokens))
    assert after.status_code == 200
    assert after.json()["name"] == "New Name"


async def test_put_me_with_empty_body_returns_current_user(client: AsyncClient) -> None:
    await _register(client, "empty@example.com")
    tokens = await _login(client, "empty@example.com")

    response = await client.put("/api/v1/users/me", json={}, headers=_auth_headers(tokens))

    assert response.status_code == 200
    assert response.json()["email"] == "empty@example.com"
    assert response.json()["name"] == "Test User"


async def test_put_me_with_taken_email_returns_409(client: AsyncClient) -> None:
    await _register(client, "taken@example.com")
    await _register(client, "other@example.com")
    tokens = await _login(client, "taken@example.com")

    response = await client.put(
        "/api/v1/users/me",
        json={"email": "other@example.com"},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 409


async def test_put_me_with_own_email_is_ok(client: AsyncClient) -> None:
    await _register(client, "same@example.com")
    tokens = await _login(client, "same@example.com")

    response = await client.put(
        "/api/v1/users/me",
        json={"email": "same@example.com"},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 200
    assert response.json()["email"] == "same@example.com"


async def test_post_me_password_with_correct_old_password(client: AsyncClient) -> None:
    await _register(client, "password@example.com")
    tokens = await _login(client, "password@example.com")

    response = await client.post(
        "/api/v1/users/me/password",
        json={"old_password": "secret123", "new_password": "newsecret123"},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 204

    new_tokens = await _login(client, "password@example.com", "newsecret123")
    assert new_tokens["access_token"]

    old_login = await client.post(
        "/api/v1/auth/login",
        data={"username": "password@example.com", "password": "secret123"},
    )
    assert old_login.status_code == 401


async def test_post_me_password_with_wrong_old_password_returns_400(client: AsyncClient) -> None:
    await _register(client, "wrongold@example.com")
    tokens = await _login(client, "wrongold@example.com")

    response = await client.post(
        "/api/v1/users/me/password",
        json={"old_password": "wrongpass", "new_password": "newsecret123"},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    "payload",
    [{"old_password": "secret123"}, {"new_password": "newsecret123"}],
)
async def test_post_me_password_missing_field_returns_422(
    client: AsyncClient, payload: dict
) -> None:
    await _register(client, "missing@example.com")
    tokens = await _login(client, "missing@example.com")

    response = await client.post(
        "/api/v1/users/me/password",
        json=payload,
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 422


async def test_list_users_without_token_returns_401(client: AsyncClient) -> None:
    response = await client.get("/api/v1/users/")

    assert response.status_code == 401


async def test_list_users_with_regular_user_returns_403(
    client: AsyncClient, admin_token: str
) -> None:
    await _register(client, "regular@example.com")
    tokens = await _login(client, "regular@example.com")

    response = await client.get(
        "/api/v1/users/", headers=_auth_headers(tokens)
    )

    assert response.status_code == 403


async def test_list_users_with_admin_returns_all_users(
    client: AsyncClient, admin_token: str
) -> None:
    await _register(client, "listed@example.com")

    response = await client.get(
        "/api/v1/users/", headers={"Authorization": f"Bearer {admin_token}"}
    )

    assert response.status_code == 200
    data = response.json()
    emails = [user["email"] for user in data["items"]]
    assert "admin@example.com" in emails
    assert "listed@example.com" in emails


@pytest.mark.asyncio
async def test_users_pagination(client: AsyncClient, admin_token: str) -> None:
    # register 3 users
    for i in range(3):
        await _register(client, f"user-pag-{i}@example.com")

    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # empty offset/limit defaults
    r = await client.get("/api/v1/users/", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["limit"] == 20
    assert data["offset"] == 0
    assert data["total"] >= 4  # admin + 3 registered
    assert len(data["items"]) == data["total"]

    # limit=2 -> items=2
    r = await client.get("/api/v1/users/?limit=2", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["limit"] == 2
    assert data["offset"] == 0
    assert len(data["items"]) == 2

    # offset=2 -> items=total-2
    r = await client.get("/api/v1/users/?offset=2", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["offset"] == 2
    assert len(data["items"]) == data["total"] - 2

    # limit=0 -> 422
    r = await client.get("/api/v1/users/?limit=0", headers=admin_headers)
    assert r.status_code == 422

    # limit=101 -> 422
    r = await client.get("/api/v1/users/?limit=101", headers=admin_headers)
    assert r.status_code == 422


async def test_get_user_by_id_with_admin_returns_user(
    client: AsyncClient, admin_token: str
) -> None:
    created = await _register(client, "target@example.com")

    response = await client.get(
        f"/api/v1/users/{created['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "target@example.com"


async def test_get_user_by_id_with_regular_user_returns_403(
    client: AsyncClient, admin_token: str
) -> None:
    await _register(client, "target@example.com")
    tokens = await _login(client, "target@example.com")

    response = await client.get(
        "/api/v1/users/1", headers=_auth_headers(tokens)
    )

    assert response.status_code == 403


async def test_get_user_by_id_with_admin_returns_404(
    client: AsyncClient, admin_token: str
) -> None:
    response = await client.get(
        "/api/v1/users/999999",
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert response.status_code == 404


async def test_delete_user_by_admin_returns_204(
    client: AsyncClient, admin_token: str
) -> None:
    created = await _register(client, "delete-me@example.com")

    response = await client.delete(
        f"/api/v1/users/{created['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert response.status_code == 204

    after = await client.get(
        f"/api/v1/users/{created['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert after.status_code == 404


async def test_delete_self_by_admin_returns_403(
    client: AsyncClient, admin_user, admin_token: str
) -> None:
    response = await client.delete(
        f"/api/v1/users/{admin_user.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert response.status_code == 403


async def test_delete_user_by_regular_user_returns_403(
    client: AsyncClient, admin_token: str
) -> None:
    created = await _register(client, "delete-regular@example.com")
    tokens = await _login(client, "delete-regular@example.com")

    response = await client.delete(
        f"/api/v1/users/{created['id']}",
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 403


async def test_delete_nonexistent_user_by_admin_returns_404(
    client: AsyncClient, admin_token: str
) -> None:
    response = await client.delete(
        "/api/v1/users/999999",
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert response.status_code == 404


async def test_post_me_avatar_valid_upload_returns_200(client: AsyncClient) -> None:
    await _register(client, "avatar@example.com")
    tokens = await _login(client, "avatar@example.com")

    response = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("avatar.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["avatar_url"] is not None
    assert data["avatar_url"].startswith("/uploads/avatars/")
    assert data["avatar_url"].endswith(".png")


async def test_avatar_url_in_article_response(client: AsyncClient) -> None:
    await _register(client, "article-avatar@example.com")
    avatar_url = await _upload_avatar(client, "article-avatar@example.com")

    article_id = await _create_article(client, "article-avatar@example.com", "Article with avatar")

    response = await client.get(f"/api/v1/articles/{article_id}")

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["user"]["avatar_url"] == avatar_url
    assert data["user"]["avatar_url"].startswith("/uploads/avatars/")


async def test_avatar_url_in_articles_list(client: AsyncClient) -> None:
    await _register(client, "list-avatar@example.com")
    avatar_url = await _upload_avatar(client, "list-avatar@example.com")

    article_id = await _create_article(client, "list-avatar@example.com", "Article listed")

    response = await client.get("/api/v1/articles/")

    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert any(item["id"] == article_id for item in items)
    listed = next(item for item in items if item["id"] == article_id)
    assert listed["user"]["avatar_url"] == avatar_url
    assert listed["user"]["avatar_url"].startswith("/uploads/avatars/")


async def test_avatar_url_in_comment_response(client: AsyncClient) -> None:
    await _register(client, "comment-avatar@example.com")
    avatar_url = await _upload_avatar(client, "comment-avatar@example.com")

    article_id = await _create_article(client, "comment-avatar@example.com", "Article for comment")

    response = await client.post(
        "/api/v1/comments/",
        json={"text": "comment with avatar", "article_id": article_id},
        headers=_auth_headers(await _login(client, "comment-avatar@example.com")),
    )
    assert response.status_code == 201, response.text

    response = await client.get(f"/api/v1/articles/{article_id}/comments")

    assert response.status_code == 200, response.text
    comments = response.json()
    assert len(comments) == 1
    assert comments[0]["user"]["avatar_url"] == avatar_url
    assert comments[0]["user"]["avatar_url"].startswith("/uploads/avatars/")


async def test_avatar_url_in_users_list(client: AsyncClient, admin_token: str) -> None:
    await _register(client, "users-list-avatar@example.com")
    avatar_url = await _upload_avatar(client, "users-list-avatar@example.com")

    response = await client.get(
        "/api/v1/users/", headers={"Authorization": f"Bearer {admin_token}"}
    )

    assert response.status_code == 200, response.text
    users = response.json()["items"]
    listed = next(user for user in users if user["email"] == "users-list-avatar@example.com")
    assert listed["avatar_url"] == avatar_url
    assert listed["avatar_url"].startswith("/uploads/avatars/")


async def test_avatar_url_null_when_not_uploaded(client: AsyncClient) -> None:
    await _register(client, "no-avatar@example.com")

    article_id = await _create_article(client, "no-avatar@example.com", "Article without avatar")

    response = await client.get(f"/api/v1/articles/{article_id}")

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["user"]["avatar_url"] is None


async def test_post_me_avatar_invalid_type_returns_415(client: AsyncClient) -> None:
    await _register(client, "avatartype@example.com")
    tokens = await _login(client, "avatartype@example.com")

    response = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("document.pdf", b"%PDF-1.4", "application/pdf")},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 415


async def test_post_me_avatar_too_large_returns_413(client: AsyncClient) -> None:
    await _register(client, "avatarlarge@example.com")
    tokens = await _login(client, "avatarlarge@example.com")

    large_content = b"x" * (2 * 1024 * 1024 + 1)

    response = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("large.png", large_content, "image/png")},
        headers=_auth_headers(tokens),
    )

    assert response.status_code == 413
