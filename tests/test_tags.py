import pytest


@pytest.mark.asyncio
async def test_tag_crud(client):
    r = await client.post("/api/v1/tags/", json={"name": "Python"})
    assert r.status_code == 201
    tag = r.json()
    assert tag["name"] == "Python"
    assert tag["slug"] == "python"
    tid = tag["id"]

    r = await client.post("/api/v1/tags/", json={"name": "Python"})
    assert r.status_code == 409

    r = await client.get("/api/v1/tags/")
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = await client.get(f"/api/v1/tags/{tid}")
    assert r.status_code == 200

    r = await client.get("/api/v1/tags/9999")
    assert r.status_code == 404

    r = await client.put(f"/api/v1/tags/{tid}", json={"name": "Py"})
    assert r.status_code == 200
    assert r.json()["name"] == "Py"
    assert r.json()["slug"] == "py"

    r = await client.put("/api/v1/tags/9999", json={"name": "X"})
    assert r.status_code == 404

    r = await client.delete(f"/api/v1/tags/{tid}")
    assert r.status_code == 204

    r = await client.delete(f"/api/v1/tags/{tid}")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_tag_isolation(client):
    r = await client.get("/api/v1/tags/")
    assert r.status_code == 200
    assert r.json() == []
