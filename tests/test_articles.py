import pytest
from httpx import AsyncClient

from tests.helpers import _auth_headers, _login, _register


@pytest.mark.asyncio
async def test_article_crud(client):
    # empty list
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}

    # create without token -> 401
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "category_id": 9999},
    )
    assert r.status_code == 401

    # create with non-existent category/tag -> 404
    await _register(client, "owner@example.com")
    tokens = await _login(client, "owner@example.com")
    headers = _auth_headers(tokens)

    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "category_id": 9999},
        headers=headers,
    )
    assert r.status_code == 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "tag_ids": [9999]},
        headers=headers,
    )
    assert r.status_code == 404

    # create
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Hello", "content": "world"},
        headers=headers,
    )
    assert r.status_code == 201
    art = r.json()
    assert art["title"] == "Hello"
    assert art["slug"] == "hello"
    assert art["user"]["email"] == "owner@example.com"
    # author id must equal the authenticated user id
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["id"] == art["user"]["id"]
    aid = art["id"]

    # duplicate slug -> auto-suffixed "hello-2"
    r = await client.post(
        "/api/v1/articles/", json={"title": "Hello"}, headers=headers
    )
    assert r.status_code == 201
    assert r.json()["slug"] == "hello-2"

    # get
    r = await client.get(f"/api/v1/articles/{aid}")
    assert r.status_code == 200
    assert r.json()["title"] == "Hello"

    # get not found
    r = await client.get("/api/v1/articles/9999")
    assert r.status_code == 404

    # PUT update title, content
    r = await client.put(
        f"/api/v1/articles/{aid}",
        json={"title": "Updated", "content": "new"},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["title"] == "Updated"
    assert r.json()["slug"] == "updated"
    assert r.json()["content"] == "new"

    # PUT reset category_id to null, user_id ignored
    r = await client.put(
        f"/api/v1/articles/{aid}",
        json={
            "title": "Updated",
            "content": "new",
            "category_id": None,
            "user_id": None,
        },
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["category"] is None
    assert r.json()["user"]["email"] == "owner@example.com"

    # PUT not found
    r = await client.put(
        "/api/v1/articles/9999", json={"title": "X", "content": "c"}, headers=headers
    )
    assert r.status_code == 404

    # empty title -> 422
    r = await client.post("/api/v1/articles/", json={"title": ""}, headers=headers)
    assert r.status_code == 422

    # DELETE
    r = await client.delete(f"/api/v1/articles/{aid}", headers=headers)
    assert r.status_code == 204

    # subsequent GET -> 404
    r = await client.get(f"/api/v1/articles/{aid}")
    assert r.status_code == 404

    # DELETE not found
    r = await client.delete(f"/api/v1/articles/{aid}", headers=headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_article_isolation(client):
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


@pytest.mark.asyncio
async def test_article_requires_auth_for_write(client: AsyncClient) -> None:
    r = await client.post("/api/v1/articles/", json={"title": "No auth"})
    assert r.status_code == 401

    r = await client.put("/api/v1/articles/1", json={"title": "No auth"})
    assert r.status_code == 401

    r = await client.delete("/api/v1/articles/1")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_article_owner_can_update_and_delete(client: AsyncClient) -> None:
    await _register(client, "owner2@example.com")
    tokens = await _login(client, "owner2@example.com")
    headers = _auth_headers(tokens)

    created = await client.post(
        "/api/v1/articles/",
        json={"title": "Mine"},
        headers=headers,
    )
    assert created.status_code == 201
    article_id = created.json()["id"]

    updated = await client.put(
        f"/api/v1/articles/{article_id}",
        json={"title": "Mine updated"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Mine updated"

    deleted = await client.delete(f"/api/v1/articles/{article_id}", headers=headers)
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_article_non_owner_cannot_update_or_delete(client: AsyncClient) -> None:
    await _register(client, "owner3@example.com")
    owner_tokens = await _login(client, "owner3@example.com")

    created = await client.post(
        "/api/v1/articles/",
        json={"title": "Not mine"},
        headers=_auth_headers(owner_tokens),
    )
    assert created.status_code == 201
    article_id = created.json()["id"]

    await _register(client, "intruder@example.com")
    intruder_tokens = await _login(client, "intruder@example.com")
    intruder_headers = _auth_headers(intruder_tokens)

    r = await client.put(
        f"/api/v1/articles/{article_id}",
        json={"title": "Hacked"},
        headers=intruder_headers,
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "Not enough permissions"

    r = await client.delete(f"/api/v1/articles/{article_id}", headers=intruder_headers)
    assert r.status_code == 403

    # article still exists and unchanged
    r = await client.get(f"/api/v1/articles/{article_id}")
    assert r.status_code == 200
    assert r.json()["title"] == "Not mine"


@pytest.mark.asyncio
async def test_article_superuser_can_update_and_delete(
    client: AsyncClient, admin_token: str
) -> None:
    await _register(client, "owner4@example.com")
    owner_tokens = await _login(client, "owner4@example.com")

    created = await client.post(
        "/api/v1/articles/",
        json={"title": "Admin target"},
        headers=_auth_headers(owner_tokens),
    )
    assert created.status_code == 201
    article_id = created.json()["id"]

    r = await client.put(
        f"/api/v1/articles/{article_id}",
        json={"title": "Admin updated"},
        headers=_auth_headers({"access_token": admin_token}),
    )
    assert r.status_code == 200
    assert r.json()["title"] == "Admin updated"

    r = await client.delete(
        f"/api/v1/articles/{article_id}",
        headers=_auth_headers({"access_token": admin_token}),
    )
    assert r.status_code == 204


@pytest.mark.asyncio
async def test_articles_pagination(client):
    await _register(client, "pag@example.com")
    tokens = await _login(client, "pag@example.com")
    headers = _auth_headers(tokens)

    # empty list
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}

    # create 3 articles
    for i in range(3):
        r = await client.post(
            "/api/v1/articles/",
            json={"title": f"Article {i}", "content": f"content {i}"},
            headers=headers,
        )
        assert r.status_code == 201

    # total=3, limit=2 -> items=2
    r = await client.get("/api/v1/articles/?limit=2")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 3
    assert data["limit"] == 2
    assert data["offset"] == 0
    assert len(data["items"]) == 2

    # offset=2 -> items=1
    r = await client.get("/api/v1/articles/?offset=2")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 3
    assert data["limit"] == 20
    assert data["offset"] == 2
    assert len(data["items"]) == 1

    # limit=0 -> 422
    r = await client.get("/api/v1/articles/?limit=0")
    assert r.status_code == 422

    # limit=101 -> 422
    r = await client.get("/api/v1/articles/?limit=101")
    assert r.status_code == 422
