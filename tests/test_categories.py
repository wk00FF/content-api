import pytest


@pytest.mark.asyncio
async def test_category_crud(client):
    # create
    r = await client.post("/api/v1/categories/", json={"name": "Tech", "slug": "tech"})
    assert r.status_code == 201
    cat = r.json()
    assert cat["name"] == "Tech"
    assert cat["slug"] == "tech"
    cid = cat["id"]

    # duplicate name/slug -> 409
    r = await client.post("/api/v1/categories/", json={"name": "Tech", "slug": "tech"})
    assert r.status_code == 409

    # list
    r = await client.get("/api/v1/categories/")
    assert r.status_code == 200
    assert len(r.json()) == 1

    # get
    r = await client.get(f"/api/v1/categories/{cid}")
    assert r.status_code == 200

    # get not found
    r = await client.get("/api/v1/categories/9999")
    assert r.status_code == 404

    # update
    r = await client.put(
        f"/api/v1/categories/{cid}",
        json={"name": "Technology", "slug": "technology"},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Technology"

    # update not found
    r = await client.put("/api/v1/categories/9999", json={"name": "X", "slug": "x"})
    assert r.status_code == 404

    # invalid slug -> 422
    r = await client.post("/api/v1/categories/", json={"name": "Bad", "slug": "Hello World"})
    assert r.status_code == 422

    # delete
    r = await client.delete(f"/api/v1/categories/{cid}")
    assert r.status_code == 204

    # delete not found
    r = await client.delete(f"/api/v1/categories/{cid}")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_category_isolation(client):
    r = await client.get("/api/v1/categories/")
    assert r.status_code == 200
    assert r.json() == []