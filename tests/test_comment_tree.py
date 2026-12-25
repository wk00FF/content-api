import pytest
from httpx import AsyncClient

from tests.helpers import _auth_headers, _login, _register


async def _create_article(
    client: AsyncClient, headers: dict[str, str], title: str = "Article"
) -> int:
    response = await client.post(
        "/api/v1/articles/",
        json={"title": title, "content": "content"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _create_comment(
    client: AsyncClient, headers: dict[str, str], article_id: int, text: str = "text"
) -> int:
    response = await client.post(
        "/api/v1/comments/",
        json={"text": text, "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.asyncio
async def test_create_root_comment_sets_root_id(client: AsyncClient) -> None:
    await _register(client, "root-owner@example.com")
    tokens = await _login(client, "root-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    comment_id = await _create_comment(client, headers, article_id)

    response = await client.get(f"/api/v1/comments/{comment_id}", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["depth"] == 0
    assert data["parent_id"] is None
    assert data["root_id"] == comment_id


@pytest.mark.asyncio
async def test_reply_sets_parent_root_depth(client: AsyncClient) -> None:
    await _register(client, "reply-owner@example.com")
    tokens = await _login(client, "reply-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    root_id = await _create_comment(client, headers, article_id, "root")

    # reply на корень
    response = await client.post(
        f"/api/v1/comments/{root_id}/reply",
        json={"text": "reply 1"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    reply1 = response.json()
    assert reply1["parent_id"] == root_id
    assert reply1["root_id"] == root_id
    assert reply1["depth"] == 1

    # reply на reply
    response = await client.post(
        f"/api/v1/comments/{reply1['id']}/reply",
        json={"text": "reply 2"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    reply2 = response.json()
    assert reply2["parent_id"] == reply1["id"]
    assert reply2["root_id"] == root_id
    assert reply2["depth"] == 2


@pytest.mark.asyncio
async def test_reply_depth_capped_at_5(client: AsyncClient) -> None:
    await _register(client, "depth-owner@example.com")
    tokens = await _login(client, "depth-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    root_id = await _create_comment(client, headers, article_id, "root")

    prev_id = root_id
    for i in range(5):
        response = await client.post(
            f"/api/v1/comments/{prev_id}/reply",
            json={"text": f"reply {i}"},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        prev_id = response.json()["id"]

    # Теперь prev_id имеет depth=5. Делаем ещё один reply — depth должен остаться 5.
    response = await client.post(
        f"/api/v1/comments/{prev_id}/reply",
        json={"text": "reply capped"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    capped = response.json()
    assert capped["depth"] == 5
    assert capped["parent_id"] == prev_id
    assert capped["root_id"] == root_id


@pytest.mark.asyncio
async def test_reply_requires_auth(client: AsyncClient) -> None:
    await _register(client, "auth-owner@example.com")
    tokens = await _login(client, "auth-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    root_id = await _create_comment(client, headers, article_id, "root")

    response = await client.post(
        f"/api/v1/comments/{root_id}/reply",
        json={"text": "no auth reply"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_reply_nonexistent_comment_404(client: AsyncClient) -> None:
    await _register(client, "nonexist@example.com")
    tokens = await _login(client, "nonexist@example.com")
    headers = _auth_headers(tokens)

    response = await client.post(
        "/api/v1/comments/9999/reply",
        json={"text": "x"},
        headers=headers,
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_article_comments_tree(client: AsyncClient) -> None:
    await _register(client, "tree-owner@example.com")
    tokens = await _login(client, "tree-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    root_id = await _create_comment(client, headers, article_id, "root")

    # Сделаем r1 reply на root
    response = await client.post(
        f"/api/v1/comments/{root_id}/reply",
        json={"text": "r1"},
        headers=headers,
    )
    assert response.status_code == 201
    r1_id = response.json()["id"]

    response = await client.post(
        f"/api/v1/comments/{root_id}/reply",
        json={"text": "r2"},
        headers=headers,
    )
    assert response.status_code == 201
    r2_id = response.json()["id"]

    # reply на r1
    response = await client.post(
        f"/api/v1/comments/{r1_id}/reply",
        json={"text": "r1-child"},
        headers=headers,
    )
    assert response.status_code == 201

    response = await client.get(
        f"/api/v1/articles/{article_id}/comments"
    )
    assert response.status_code == 200, response.text
    roots = response.json()
    assert len(roots) == 1
    assert roots[0]["id"] == root_id
    assert len(roots[0]["replies"]) == 2
    reply_ids = {r["id"] for r in roots[0]["replies"]}
    assert r1_id in reply_ids
    assert r2_id in reply_ids
    r1_reply = next(r for r in roots[0]["replies"] if r["id"] == r1_id)
    assert len(r1_reply["replies"]) == 1


@pytest.mark.asyncio
async def test_article_comments_tree_is_liked(client: AsyncClient) -> None:
    await _register(client, "like-tree@example.com")
    tokens = await _login(client, "like-tree@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    root_id = await _create_comment(client, headers, article_id, "root")

    response = await client.post(
        f"/api/v1/comments/{root_id}/reply",
        json={"text": "reply"},
        headers=headers,
    )
    assert response.status_code == 201
    reply_id = response.json()["id"]

    # Лайкаем корень и reply
    await client.post(f"/api/v1/comments/{root_id}/like", headers=headers)
    await client.post(f"/api/v1/comments/{reply_id}/like", headers=headers)

    # GET дерева с токеном
    response = await client.get(
        f"/api/v1/articles/{article_id}/comments", headers=headers
    )
    assert response.status_code == 200
    roots = response.json()
    assert len(roots) == 1
    assert roots[0]["is_liked"] is True
    assert roots[0]["likes_count"] == 1
    reply = roots[0]["replies"][0]
    assert reply["is_liked"] is True
    assert reply["likes_count"] == 1

    # Аноним
    response = await client.get(f"/api/v1/articles/{article_id}/comments")
    assert response.status_code == 200
    roots = response.json()
    assert roots[0]["is_liked"] is False
    assert roots[0]["likes_count"] == 1
    reply = roots[0]["replies"][0]
    assert reply["is_liked"] is False
    assert reply["likes_count"] == 1


@pytest.mark.asyncio
async def test_article_comments_404(client: AsyncClient) -> None:
    response = await client.get("/api/v1/articles/9999/comments")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_delete_parent_cascades_children(client: AsyncClient) -> None:
    await _register(client, "cascade-owner@example.com")
    tokens = await _login(client, "cascade-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    root_id = await _create_comment(client, headers, article_id, "root")

    response = await client.post(
        f"/api/v1/comments/{root_id}/reply",
        json={"text": "child"},
        headers=headers,
    )
    assert response.status_code == 201

    response = await client.delete(
        f"/api/v1/comments/{root_id}", headers=headers
    )
    assert response.status_code == 204

    response = await client.get(f"/api/v1/articles/{article_id}/comments")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_article_comments_anonymous(client: AsyncClient) -> None:
    await _register(client, "anon-owner@example.com")
    tokens = await _login(client, "anon-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    await _create_comment(client, headers, article_id, "text")

    response = await client.get(f"/api/v1/articles/{article_id}/comments")
    assert response.status_code == 200
    roots = response.json()
    assert len(roots) == 1
    assert roots[0]["is_liked"] is False
