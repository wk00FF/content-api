import pytest


@pytest.mark.asyncio
async def test_comment_crud(client):
    # need an article first
    r = await client.post("/api/v1/articles/", json={"title": "A", "slug": "a", "content": "c"})
    assert r.status_code == 201
    article_id = r.json()["id"]

    r = await client.post("/api/v1/comments/", json={"text": "hello", "article_id": article_id})
    assert r.status_code == 201
    comment = r.json()
    assert comment["text"] == "hello"
    cid = comment["id"]

    # create with non-existent article -> 404
    r = await client.post("/api/v1/comments/", json={"text": "x", "article_id": 9999})
    assert r.status_code == 404

    # empty text -> 422
    r = await client.post("/api/v1/comments/", json={"text": "", "article_id": article_id})
    assert r.status_code == 422

    r = await client.get("/api/v1/comments/")
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = await client.get(f"/api/v1/comments/{cid}")
    assert r.status_code == 200

    r = await client.get("/api/v1/comments/9999")
    assert r.status_code == 404

    r = await client.put(
        f"/api/v1/comments/{cid}",
        json={"text": "updated", "article_id": article_id},
    )
    assert r.status_code == 200
    assert r.json()["text"] == "updated"

    r = await client.put("/api/v1/comments/9999", json={"text": "x", "article_id": article_id})
    assert r.status_code == 404

    r = await client.delete(f"/api/v1/comments/{cid}")
    assert r.status_code == 204

    r = await client.delete(f"/api/v1/comments/{cid}")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_comment_isolation(client):
    r = await client.get("/api/v1/comments/")
    assert r.status_code == 200
    assert r.json() == []