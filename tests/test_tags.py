import pytest


@pytest.mark.asyncio
async def test_tag_crud(client):
    r = await client.post("/api/v1/tags/", json={"name": "Python", "slug": "python"})
    assert r.status_code == 201
    tag = r.json()
    assert tag["name"] == "Python"
    tid = tag["id"]

    r = await client.post("/api/v1/tags/", json={"name": "Python", "slug": "python"})
    assert r.status_code == 409

    r = await client.get("/api/v1/tags/")
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = await client.get(f"/api/v1/tags/{tid}")
    assert r.status_code == 200

    r = await client.get("/api/v1/tags/9999")
    assert r.status_code == 404

    r = await client.put(f"/api/v1/tags/{tid}", json={"name": "Py", "slug": "py"})
    assert r.status_code == 200
    assert r.json()["name"] == "Py"

    r = await client.put("/api/v1/tags/9999", json={"name": "X", "slug": "x"})
    assert r.status_code == 404

    r = await client.post("/api/v1/tags/", json={"name": "Bad", "slug": "Hello World"})
    assert r.status_code == 422

    r = await client.delete(f"/api/v1/tags/{tid}")
    assert r.status_code == 204

    r = await client.delete(f"/api/v1/tags/{tid}")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_tag_isolation(client):
    r = await client.get("/api/v1/tags/")
    assert r.status_code == 200
    assert r.json() == []