import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.comment import Comment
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
async def test_article_delete_cascades_comments_tree(client: AsyncClient, test_session) -> None:
    await _register(client, "cascade-owner@example.com")
    tokens = await _login(client, "cascade-owner@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)

    # root comment
    root_id = await _create_comment(client, headers, article_id, "root")

    # reply depth 1
    response = await client.post(
        f"/api/v1/comments/{root_id}/reply",
        json={"text": "reply 1"},
        headers=headers,
    )
    assert response.status_code == 201
    reply1_id = response.json()["id"]

    # reply depth 2
    response = await client.post(
        f"/api/v1/comments/{reply1_id}/reply",
        json={"text": "reply 2"},
        headers=headers,
    )
    assert response.status_code == 201
    reply2_id = response.json()["id"]

    # another root comment
    root2_id = await _create_comment(client, headers, article_id, "root2")

    # delete article
    response = await client.delete(f"/api/v1/articles/{article_id}", headers=headers)
    assert response.status_code == 204

    # article gone
    response = await client.get(f"/api/v1/articles/{article_id}")
    assert response.status_code == 404

    # no orphan comments in DB
    result = await test_session.execute(
        select(Comment).where(Comment.article_id == article_id)
    )
    assert result.scalars().all() == []

    # no orphan comments by id
    for cid in (root_id, reply1_id, reply2_id, root2_id):
        result = await test_session.execute(
            select(Comment).where(Comment.id == cid)
        )
        assert result.scalars().first() is None

    # cache cleaned
    from app.cache import get_cache
    for cid in (root_id, reply1_id, reply2_id, root2_id):
        assert await get_cache(f"comment:{cid}") is None
    assert await get_cache(f"article:{article_id}") is None