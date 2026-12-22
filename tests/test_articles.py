import pytest


@pytest.mark.asyncio
async def test_article_crud(client):
    # empty list
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == []

    # create with non-existent category/user/tag -> 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "category_id": 9999},
    )
    assert r.status_code == 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "user_id": 9999},
    )
    assert r.status_code == 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "tag_ids": [9999]},
    )
    assert r.status_code == 404

    # create
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Hello", "content": "world"},
    )
    assert r.status_code == 201
    art = r.json()
    assert art["title"] == "Hello"
    assert art["slug"] == "hello"
    aid = art["id"]

    # duplicate slug -> auto-suffixed "hello-2"
    r = await client.post(
        "/api/v1/articles/", json={"title": "Hello"}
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
    )
    assert r.status_code == 200
    assert r.json()["title"] == "Updated"
    assert r.json()["slug"] == "updated"
    assert r.json()["content"] == "new"

    # PUT reset category_id and user_id to null
    r = await client.put(
        f"/api/v1/articles/{aid}",
        json={
            "title": "Updated",
            "content": "new",
            "category_id": None,
            "user_id": None,
        },
    )
    assert r.status_code == 200
    assert r.json()["category"] is None
    assert r.json()["user"] is None

    # PUT not found
    r = await client.put(
        "/api/v1/articles/9999", json={"title": "X", "content": "c"}
    )
    assert r.status_code == 404

    # empty title -> 422
    r = await client.post("/api/v1/articles/", json={"title": ""})
    assert r.status_code == 422

    # DELETE
    r = await client.delete(f"/api/v1/articles/{aid}")
    assert r.status_code == 204

    # subsequent GET -> 404
    r = await client.get(f"/api/v1/articles/{aid}")
    assert r.status_code == 404

    # DELETE not found
    r = await client.delete(f"/api/v1/articles/{aid}")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_article_isolation(client):
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == []
