import pytest
from httpx import AsyncClient

from tests.helpers import _auth_headers, _login, _register


async def _create_article(
    client: AsyncClient, headers: dict[str, str], title: str = "Article"
) -> int:
    response = await client.post(
        "/api/v1/articles/",
        json={"title": title, "content": "content"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.asyncio
async def test_comment_crud(client: AsyncClient) -> None:
    await _register(client, "comment-owner@example.com")
    tokens = await _login(client, "comment-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)

    response = await client.post(
        "/api/v1/comments/",
        json={"text": "hello", "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    comment = response.json()
    assert comment["text"] == "hello"
    assert comment["article_id"] == article_id
    comment_id = comment["id"]

    # create with non-existent article -> 404
    response = await client.post(
        "/api/v1/comments/",
        json={"text": "x", "article_id": 9999},
        headers=headers,
    )
    assert response.status_code == 404

    # empty text -> 422
    response = await client.post(
        "/api/v1/comments/",
        json={"text": "", "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 422

    # GET is public
    response = await client.get("/api/v1/comments/")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1

    response = await client.get(f"/api/v1/comments/{comment_id}")
    assert response.status_code == 200

    response = await client.get("/api/v1/comments/9999")
    assert response.status_code == 404

    # PUT own comment -> 200
    response = await client.put(
        f"/api/v1/comments/{comment_id}",
        json={"text": "updated", "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["text"] == "updated"

    # PUT not found -> 404
    response = await client.put(
        "/api/v1/comments/9999",
        json={"text": "x", "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 404

    # DELETE own comment -> 204
    response = await client.delete(f"/api/v1/comments/{comment_id}", headers=headers)
    assert response.status_code == 204

    # DELETE again -> 404
    response = await client.delete(f"/api/v1/comments/{comment_id}", headers=headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_comment_requires_auth_for_write(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/comments/",
        json={"text": "no auth", "article_id": 1},
    )
    assert response.status_code == 401

    response = await client.put(
        "/api/v1/comments/1",
        json={"text": "no auth", "article_id": 1},
    )
    assert response.status_code == 401

    response = await client.delete("/api/v1/comments/1")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_comment_isolation(client: AsyncClient) -> None:
    response = await client.get("/api/v1/comments/")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


@pytest.mark.asyncio
async def test_comment_non_owner_cannot_update_or_delete(
    client: AsyncClient,
) -> None:
    await _register(client, "comment-owner2@example.com")
    owner_tokens = await _login(client, "comment-owner2@example.com")
    owner_headers = _auth_headers(owner_tokens)

    article_id = await _create_article(client, owner_headers)
    created = await client.post(
        "/api/v1/comments/",
        json={"text": "mine", "article_id": article_id},
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    comment_id = created.json()["id"]

    await _register(client, "comment-intruder@example.com")
    intruder_tokens = await _login(client, "comment-intruder@example.com")
    intruder_headers = _auth_headers(intruder_tokens)

    response = await client.put(
        f"/api/v1/comments/{comment_id}",
        json={"text": "hacked", "article_id": article_id},
        headers=intruder_headers,
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Not enough permissions"

    response = await client.delete(
        f"/api/v1/comments/{comment_id}",
        headers=intruder_headers,
    )
    assert response.status_code == 403

    # comment still exists and unchanged
    response = await client.get(f"/api/v1/comments/{comment_id}")
    assert response.status_code == 200
    assert response.json()["text"] == "mine"


@pytest.mark.asyncio
async def test_comment_superuser_can_update_and_delete(
    client: AsyncClient, admin_token: str
) -> None:
    await _register(client, "comment-owner3@example.com")
    owner_tokens = await _login(client, "comment-owner3@example.com")
    owner_headers = _auth_headers(owner_tokens)

    article_id = await _create_article(client, owner_headers)
    created = await client.post(
        "/api/v1/comments/",
        json={"text": "admin target", "article_id": article_id},
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    comment_id = created.json()["id"]

    admin_headers = _auth_headers({"access_token": admin_token})

    response = await client.put(
        f"/api/v1/comments/{comment_id}",
        json={"text": "admin updated", "article_id": article_id},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["text"] == "admin updated"

    response = await client.delete(
        f"/api/v1/comments/{comment_id}",
        headers=admin_headers,
    )
    assert response.status_code == 204


@pytest.mark.asyncio
async def test_comments_pagination_and_filter(client: AsyncClient) -> None:
    await _register(client, "comment-pag@example.com")
    tokens = await _login(client, "comment-pag@example.com")
    headers = _auth_headers(tokens)

    # create 2 articles
    aid1 = await _create_article(client, headers, "Article 1")
    aid2 = await _create_article(client, headers, "Article 2")

    # create comments: 2 for article 1, 1 for article 2
    for i in range(2):
        await client.post(
            "/api/v1/comments/",
            json={"text": f"c1-{i}", "article_id": aid1},
            headers=headers,
        )
    await client.post(
        "/api/v1/comments/",
        json={"text": "c2-0", "article_id": aid2},
        headers=headers,
    )

    # empty offset/limit defaults
    r = await client.get("/api/v1/comments/")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 3
    assert data["limit"] == 20
    assert data["offset"] == 0
    assert len(data["items"]) == 3

    # limit=1 -> items=1
    r = await client.get("/api/v1/comments/?limit=1")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 3
    assert data["limit"] == 1
    assert len(data["items"]) == 1

    # filter by article_id=aid1 -> 2 items
    r = await client.get(f"/api/v1/comments/?article_id={aid1}")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2
    for item in data["items"]:
        assert item["article_id"] == aid1

    # filter by article_id=aid2 -> 1 item
    r = await client.get(f"/api/v1/comments/?article_id={aid2}")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["article_id"] == aid2

    # limit=0 -> 422
    r = await client.get("/api/v1/comments/?limit=0")
    assert r.status_code == 422

    # limit=101 -> 422
    r = await client.get("/api/v1/comments/?limit=101")
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_comment_get_includes_user(client: AsyncClient) -> None:
    await _register(client, "comment-user@example.com")
    tokens = await _login(client, "comment-user@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)

    response = await client.post(
        "/api/v1/comments/",
        json={"text": "hello with user", "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    comment = response.json()
    comment_id = comment["id"]

    response = await client.get(f"/api/v1/comments/{comment_id}")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["user"] is not None
    assert data["user"]["id"] == comment["user_id"]
    assert isinstance(data["user"]["name"], str)
    assert len(data["user"]["name"]) > 0


@pytest.mark.asyncio
async def test_comment_list_includes_user(client: AsyncClient) -> None:
    await _register(client, "comment-list-user@example.com")
    tokens = await _login(client, "comment-list-user@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)

    await client.post(
        "/api/v1/comments/",
        json={"text": "c1", "article_id": article_id},
        headers=headers,
    )
    await client.post(
        "/api/v1/comments/",
        json={"text": "c2", "article_id": article_id},
        headers=headers,
    )

    response = await client.get("/api/v1/comments/")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == 2
    for item in data["items"]:
        assert item["user"] is not None
        assert "id" in item["user"]
        assert "name" in item["user"]


@pytest.mark.asyncio
async def test_comment_user_null_when_user_deleted(
    client: AsyncClient, test_session
) -> None:
    # Статья принадлежит другому пользователю, чтобы удаление комментатора
    # не каскадно удалило статью и комментарий.
    await _register(client, "comment-article-owner@example.com")
    owner_tokens = await _login(client, "comment-article-owner@example.com")
    owner_headers = _auth_headers(owner_tokens)
    article_id = await _create_article(client, owner_headers)

    await _register(client, "comment-delete-user@example.com")
    tokens = await _login(client, "comment-delete-user@example.com")
    headers = _auth_headers(tokens)

    response = await client.post(
        "/api/v1/comments/",
        json={"text": "orphan comment", "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    comment = response.json()
    comment_id = comment["id"]
    user_id = comment["user_id"]

    # Удаляем пользователя через test_session
    from app.models.user import User

    user = await test_session.get(User, user_id)
    assert user is not None
    await test_session.delete(user)
    await test_session.commit()

    # GET комментария — user должен быть null, без падения
    response = await client.get(f"/api/v1/comments/{comment_id}")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["user"] is None
    assert data["user_id"] is None

    # GET списка — user тоже null
    response = await client.get("/api/v1/comments/")
    assert response.status_code == 200, response.text
    data = response.json()
    for item in data["items"]:
        if item["id"] == comment_id:
            assert item["user"] is None