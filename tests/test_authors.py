import pytest


@pytest.mark.asyncio
async def test_author_crud(client):
    r = await client.post("/api/v1/authors/", json={"name": "John", "email": "john@example.com"})
    assert r.status_code == 201
    author = r.json()
    assert author["name"] == "John"
    aid = author["id"]

    # duplicate email -> 409
    r = await client.post("/api/v1/authors/", json={"name": "Jane", "email": "john@example.com"})
    assert r.status_code == 409

    r = await client.get("/api/v1/authors/")
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = await client.get(f"/api/v1/authors/{aid}")
    assert r.status_code == 200

    r = await client.get("/api/v1/authors/9999")
    assert r.status_code == 404

    r = await client.put(
        f"/api/v1/authors/{aid}",
        json={"name": "Johnny", "email": "johnny@example.com"},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Johnny"

    r = await client.put("/api/v1/authors/9999", json={"name": "X", "email": "x@example.com"})
    assert r.status_code == 404

    # invalid email -> 422
    r = await client.post("/api/v1/authors/", json={"name": "Bad", "email": "not-an-email"})
    assert r.status_code == 422

    # empty name -> 422
    r = await client.post("/api/v1/authors/", json={"name": "", "email": "empty@example.com"})
    assert r.status_code == 422

    r = await client.delete(f"/api/v1/authors/{aid}")
    assert r.status_code == 204

    r = await client.delete(f"/api/v1/authors/{aid}")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_author_isolation(client):
    r = await client.get("/api/v1/authors/")
    assert r.status_code == 200
    assert r.json() == []