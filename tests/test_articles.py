import pytest


@pytest.mark.asyncio
async def test_article_crud(client):
    # empty list
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == []

    # create with non-existent category/author/tag -> 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "slug": "t", "category_id": 9999},
    )
    assert r.status_code == 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "slug": "t", "author_id": 9999},
    )
    assert r.status_code == 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "slug": "t", "tag_ids": [9999]},
    )
    assert r.status_code == 404

    # create
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Hello", "slug": "hello", "content": "world"},
    )
    assert r.status_code == 201
    art = r.json()
    assert art["title"] == "Hello"
    assert art["slug"] == "hello"
    aid = art["id"]

    # duplicate slug -> 409
    r = await client.post(
        "/api/v1/articles/", json={"title": "Hello2", "slug": "hello"}
    )
    assert r.status_code == 409

    # get
    r = await client.get(f"/api/v1/articles/{aid}")
    assert r.status_code == 200
    assert r.json()["title"] == "Hello"

    # get not found
    r = await client.get("/api/v1/articles/9999")
    assert r.status_code == 404

    # PUT update title, slug, content
    r = await client.put(
        f"/api/v1/articles/{aid}",
        json={"title": "Updated", "slug": "updated", "content": "new"},
    )
    assert r.status_code == 200
    assert r.json()["title"] == "Updated"
    assert r.json()["slug"] == "updated"
    assert r.json()["content"] == "new"

    # PUT reset category_id and author_id to null
    r = await client.put(
        f"/api/v1/articles/{aid}",
        json={
            "title": "Updated",
            "slug": "updated",
            "content": "new",
            "category_id": None,
            "author_id": None,
        },
    )
    assert r.status_code == 200
    assert r.json()["category"] is None
    assert r.json()["author"] is None

    # PUT not found
    r = await client.put(
        "/api/v1/articles/9999", json={"title": "X", "slug": "x", "content": "c"}
    )
    assert r.status_code == 404

    # invalid slug -> 422
    r = await client.post("/api/v1/articles/", json={"title": "Bad", "slug": "Hello World"})
    assert r.status_code == 422

    # empty title -> 422
    r = await client.post("/api/v1/articles/", json={"title": "", "slug": "empty"})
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