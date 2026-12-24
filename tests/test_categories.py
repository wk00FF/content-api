import pytest


@pytest.mark.asyncio
async def test_category_crud(client, admin_token, regular_token):
    headers_admin = {"Authorization": f"Bearer {admin_token}"}
    headers_regular = {"Authorization": f"Bearer {regular_token}"}

    # POST без токена -> 401
    r = await client.post("/api/v1/categories/", json={"name": "Tech"})
    assert r.status_code == 401

    # POST обычным юзером -> 403
    r = await client.post("/api/v1/categories/", json={"name": "Tech"}, headers=headers_regular)
    assert r.status_code == 403

    # POST админом -> 201
    r = await client.post("/api/v1/categories/", json={"name": "Tech"}, headers=headers_admin)
    assert r.status_code == 201
    cat = r.json()
    assert cat["name"] == "Tech"
    assert cat["slug"] == "tech"
    cid = cat["id"]

    # duplicate name/slug -> 409
    r = await client.post("/api/v1/categories/", json={"name": "Tech"}, headers=headers_admin)
    assert r.status_code == 409

    # list (публичный) -> 200
    r = await client.get("/api/v1/categories/")
    assert r.status_code == 200
    assert len(r.json()) == 1

    # get (публичный) -> 200
    r = await client.get(f"/api/v1/categories/{cid}")
    assert r.status_code == 200

    # get not found
    r = await client.get("/api/v1/categories/9999")
    assert r.status_code == 404

    # PUT без токена -> 401
    r = await client.put(f"/api/v1/categories/{cid}", json={"name": "Technology"})
    assert r.status_code == 401

    # PUT обычным юзером -> 403
    r = await client.put(
        f"/api/v1/categories/{cid}",
        json={"name": "Technology"},
        headers=headers_regular,
    )
    assert r.status_code == 403

    # PUT админом -> 200
    r = await client.put(
        f"/api/v1/categories/{cid}",
        json={"name": "Technology"},
        headers=headers_admin,
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Technology"
    assert r.json()["slug"] == "technology"

    # update not found
    r = await client.put("/api/v1/categories/9999", json={"name": "X"}, headers=headers_admin)
    assert r.status_code == 404

    # DELETE без токена -> 401
    r = await client.delete(f"/api/v1/categories/{cid}")
    assert r.status_code == 401

    # DELETE обычным юзером -> 403
    r = await client.delete(f"/api/v1/categories/{cid}", headers=headers_regular)
    assert r.status_code == 403

    # DELETE админом -> 204
    r = await client.delete(f"/api/v1/categories/{cid}", headers=headers_admin)
    assert r.status_code == 204

    # delete not found
    r = await client.delete(f"/api/v1/categories/{cid}", headers=headers_admin)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_category_isolation(client):
    r = await client.get("/api/v1/categories/")
    assert r.status_code == 200
    assert r.json() == []
