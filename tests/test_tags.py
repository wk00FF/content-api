import pytest


@pytest.mark.asyncio
async def test_tag_crud(client, admin_token, regular_token):
    headers_admin = {"Authorization": f"Bearer {admin_token}"}
    headers_regular = {"Authorization": f"Bearer {regular_token}"}

    # POST без токена -> 401
    r = await client.post("/api/v1/tags/", json={"name": "Python"})
    assert r.status_code == 401

    # POST обычным юзером -> 403
    r = await client.post("/api/v1/tags/", json={"name": "Python"}, headers=headers_regular)
    assert r.status_code == 403

    # POST админом -> 201
    r = await client.post("/api/v1/tags/", json={"name": "Python"}, headers=headers_admin)
    assert r.status_code == 201
    tag = r.json()
    assert tag["name"] == "Python"
    assert tag["slug"] == "python"
    tid = tag["id"]

    # duplicate name/slug -> 409
    r = await client.post("/api/v1/tags/", json={"name": "Python"}, headers=headers_admin)
    assert r.status_code == 409

    # list (публичный) -> 200
    r = await client.get("/api/v1/tags/")
    assert r.status_code == 200
    assert len(r.json()) == 1

    # get (публичный) -> 200
    r = await client.get(f"/api/v1/tags/{tid}")
    assert r.status_code == 200

    # get not found
    r = await client.get("/api/v1/tags/9999")
    assert r.status_code == 404

    # PUT без токена -> 401
    r = await client.put(f"/api/v1/tags/{tid}", json={"name": "Py"})
    assert r.status_code == 401

    # PUT обычным юзером -> 403
    r = await client.put(f"/api/v1/tags/{tid}", json={"name": "Py"}, headers=headers_regular)
    assert r.status_code == 403

    # PUT админом -> 200
    r = await client.put(f"/api/v1/tags/{tid}", json={"name": "Py"}, headers=headers_admin)
    assert r.status_code == 200
    assert r.json()["name"] == "Py"
    assert r.json()["slug"] == "py"

    # update not found
    r = await client.put("/api/v1/tags/9999", json={"name": "X"}, headers=headers_admin)
    assert r.status_code == 404

    # DELETE без токена -> 401
    r = await client.delete(f"/api/v1/tags/{tid}")
    assert r.status_code == 401

    # DELETE обычным юзером -> 403
    r = await client.delete(f"/api/v1/tags/{tid}", headers=headers_regular)
    assert r.status_code == 403

    # DELETE админом -> 204
    r = await client.delete(f"/api/v1/tags/{tid}", headers=headers_admin)
    assert r.status_code == 204

    # delete not found
    r = await client.delete(f"/api/v1/tags/{tid}", headers=headers_admin)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_tag_isolation(client):
    r = await client.get("/api/v1/tags/")
    assert r.status_code == 200
    assert r.json() == []
