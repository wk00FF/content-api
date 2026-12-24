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
    assert len(response.json()) == 1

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
    assert response.json() == []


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