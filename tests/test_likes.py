import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Like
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
    client: AsyncClient, headers: dict[str, str], article_id: int, text: str = "comment"
) -> int:
    response = await client.post(
        "/api/v1/comments/",
        json={"text": text, "article_id": article_id},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.asyncio
async def test_like_article_and_idempotent(client: AsyncClient) -> None:
    await _register(client, "liker@example.com")
    tokens = await _login(client, "liker@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)

    response = await client.post(f"/api/v1/articles/{article_id}/like", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["likes_count"] == 1
    assert body["is_liked"] is True

    # repeat like -> still 200, counter does not grow
    response = await client.post(f"/api/v1/articles/{article_id}/like", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["likes_count"] == 1
    assert response.json()["is_liked"] is True

    # GET single reflects counts
    response = await client.get(f"/api/v1/articles/{article_id}", headers=headers)
    assert response.status_code == 200
    assert response.json()["likes_count"] == 1
    assert response.json()["is_liked"] is True

    # GET list reflects counts
    response = await client.get("/api/v1/articles/", headers=headers)
    assert response.status_code == 200
    item = next(a for a in response.json()["items"] if a["id"] == article_id)
    assert item["likes_count"] == 1
    assert item["is_liked"] is True


@pytest.mark.asyncio
async def test_unlike_article_and_idempotent(client: AsyncClient) -> None:
    await _register(client, "unliker@example.com")
    tokens = await _login(client, "unliker@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    await client.post(f"/api/v1/articles/{article_id}/like", headers=headers)

    response = await client.delete(f"/api/v1/articles/{article_id}/like", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["likes_count"] == 0
    assert response.json()["is_liked"] is False

    # repeat unlike -> still 200
    response = await client.delete(f"/api/v1/articles/{article_id}/like", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["likes_count"] == 0
    assert response.json()["is_liked"] is False

    # GET single reflects 0/False
    response = await client.get(f"/api/v1/articles/{article_id}", headers=headers)
    assert response.json()["likes_count"] == 0
    assert response.json()["is_liked"] is False


@pytest.mark.asyncio
async def test_like_comment(client: AsyncClient) -> None:
    await _register(client, "comment-liker@example.com")
    tokens = await _login(client, "comment-liker@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    comment_id = await _create_comment(client, headers, article_id)

    response = await client.post(f"/api/v1/comments/{comment_id}/like", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["likes_count"] == 1
    assert response.json()["is_liked"] is True

    # repeat like idempotent
    response = await client.post(f"/api/v1/comments/{comment_id}/like", headers=headers)
    assert response.status_code == 200
    assert response.json()["likes_count"] == 1

    # GET single comment reflects counts
    response = await client.get(f"/api/v1/comments/{comment_id}", headers=headers)
    assert response.json()["likes_count"] == 1
    assert response.json()["is_liked"] is True

    # GET list comments reflects counts
    response = await client.get("/api/v1/comments/", headers=headers)
    assert response.status_code == 200
    item = next(c for c in response.json()["items"] if c["id"] == comment_id)
    assert item["likes_count"] == 1
    assert item["is_liked"] is True

    # unlike
    response = await client.delete(f"/api/v1/comments/{comment_id}/like", headers=headers)
    assert response.status_code == 200
    assert response.json()["likes_count"] == 0
    assert response.json()["is_liked"] is False


@pytest.mark.asyncio
async def test_like_requires_auth(client: AsyncClient) -> None:
    await _register(client, "auth-required@example.com")
    tokens = await _login(client, "auth-required@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers, "No Auth Article")
    comment_id = await _create_comment(client, headers, article_id, "No Auth Comment")

    response = await client.post(f"/api/v1/articles/{article_id}/like")
    assert response.status_code == 401

    response = await client.delete(f"/api/v1/articles/{article_id}/like")
    assert response.status_code == 401

    response = await client.post(f"/api/v1/comments/{comment_id}/like")
    assert response.status_code == 401

    response = await client.delete(f"/api/v1/comments/{comment_id}/like")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_like_nonexistent_returns_404(client: AsyncClient) -> None:
    await _register(client, "missing@example.com")
    tokens = await _login(client, "missing@example.com")
    headers = _auth_headers(tokens)

    response = await client.post("/api/v1/articles/9999/like", headers=headers)
    assert response.status_code == 404

    response = await client.delete("/api/v1/articles/9999/like", headers=headers)
    assert response.status_code == 404

    response = await client.post("/api/v1/comments/9999/like", headers=headers)
    assert response.status_code == 404

    response = await client.delete("/api/v1/comments/9999/like", headers=headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_likes_count_anonymous(client: AsyncClient) -> None:
    await _register(client, "anon-viewer@example.com")
    tokens = await _login(client, "anon-viewer@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    comment_id = await _create_comment(client, headers, article_id)

    # someone else likes
    await _register(client, "other@example.com")
    other_tokens = await _login(client, "other@example.com")
    other_headers = _auth_headers(other_tokens)
    await client.post(f"/api/v1/articles/{article_id}/like", headers=other_headers)
    await client.post(f"/api/v1/comments/{comment_id}/like", headers=other_headers)

    # anonymous GET single: count visible, is_liked False
    response = await client.get(f"/api/v1/articles/{article_id}")
    assert response.status_code == 200
    assert response.json()["likes_count"] == 1
    assert response.json()["is_liked"] is False

    response = await client.get(f"/api/v1/comments/{comment_id}")
    assert response.status_code == 200
    assert response.json()["likes_count"] == 1
    assert response.json()["is_liked"] is False

    # anonymous GET list: count visible, is_liked False
    response = await client.get("/api/v1/articles/")
    assert response.status_code == 200
    item = next(a for a in response.json()["items"] if a["id"] == article_id)
    assert item["likes_count"] == 1
    assert item["is_liked"] is False

    response = await client.get("/api/v1/comments/")
    assert response.status_code == 200
    item = next(c for c in response.json()["items"] if c["id"] == comment_id)
    assert item["likes_count"] == 1
    assert item["is_liked"] is False


@pytest.mark.asyncio
async def test_cache_invalidation_after_like(client: AsyncClient) -> None:
    await _register(client, "cache-user@example.com")
    tokens = await _login(client, "cache-user@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)

    # warm the article cache
    response = await client.get(f"/api/v1/articles/{article_id}", headers=headers)
    assert response.json()["likes_count"] == 0

    # like via API -> cache invalidated, GET must show 1
    await client.post(f"/api/v1/articles/{article_id}/like", headers=headers)
    response = await client.get(f"/api/v1/articles/{article_id}", headers=headers)
    assert response.json()["likes_count"] == 1
    assert response.json()["is_liked"] is True

    # warm list cache, then like, then GET list must reflect new count
    response = await client.get("/api/v1/articles/", headers=headers)
    assert response.json()["items"][0]["likes_count"] == 1

    await client.delete(f"/api/v1/articles/{article_id}/like", headers=headers)
    response = await client.get("/api/v1/articles/", headers=headers)
    item = next(a for a in response.json()["items"] if a["id"] == article_id)
    assert item["likes_count"] == 0
    assert item["is_liked"] is False


@pytest.mark.asyncio
async def test_check_constraint_requires_exactly_one_target(test_session) -> None:
    from app.models import Article, Comment, User

    user = User(
        email="constraint@example.com",
        name="Constraint",
        hashed_password="x",
        is_active=True,
    )
    article = Article(title="Constraint Article", slug="constraint-article")
    comment = Comment(text="Constraint Comment", article=article, user=user)
    test_session.add_all([user, article, comment])
    await test_session.flush()

    # both FKs set -> IntegrityError from CHECK
    test_session.add(
        Like(user_id=user.id, article_id=article.id, comment_id=comment.id)
    )
    with pytest.raises(IntegrityError):
        await test_session.flush()
    await test_session.rollback()

    # neither FK set -> IntegrityError from CHECK
    test_session.add(Like(user_id=user.id))
    with pytest.raises(IntegrityError):
        await test_session.flush()
    await test_session.rollback()


@pytest.mark.asyncio
async def test_unique_constraint_prevents_duplicate_like(test_session) -> None:
    from app.models import Article, User

    user = User(
        email="unique@example.com",
        name="Unique",
        hashed_password="x",
        is_active=True,
    )
    article = Article(title="Unique Article", slug="unique-article")
    test_session.add_all([user, article])
    await test_session.flush()

    test_session.add(Like(user_id=user.id, article_id=article.id))
    await test_session.flush()

    # duplicate like -> IntegrityError from UNIQUE
    test_session.add(Like(user_id=user.id, article_id=article.id))
    with pytest.raises(IntegrityError):
        await test_session.flush()
    await test_session.rollback()

    # rollback откатывает оба добавления, строк в БД нет
    count = await test_session.scalar(select(Like).where(Like.user_id == user.id))
    assert count is None


@pytest.mark.asyncio
async def test_delete_article_with_likes(client: AsyncClient, test_session) -> None:
    await _register(client, "del-article-liker@example.com")
    tokens = await _login(client, "del-article-liker@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    await client.post(f"/api/v1/articles/{article_id}/like", headers=headers)

    response = await client.delete(f"/api/v1/articles/{article_id}", headers=headers)
    assert response.status_code == 204, response.text

    result = await test_session.execute(
        select(Like).where(Like.article_id == article_id)
    )
    assert result.scalars().first() is None


@pytest.mark.asyncio
async def test_delete_comment_with_likes(client: AsyncClient, test_session) -> None:
    await _register(client, "del-comment-liker@example.com")
    tokens = await _login(client, "del-comment-liker@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    comment_id = await _create_comment(client, headers, article_id)
    await client.post(f"/api/v1/comments/{comment_id}/like", headers=headers)

    response = await client.delete(f"/api/v1/comments/{comment_id}", headers=headers)
    assert response.status_code == 204, response.text

    result = await test_session.execute(
        select(Like).where(Like.comment_id == comment_id)
    )
    assert result.scalars().first() is None


@pytest.mark.asyncio
async def test_delete_user_with_likes(
    client: AsyncClient, test_session, admin_token: str
) -> None:
    await _register(client, "del-user-liker@example.com")
    tokens = await _login(client, "del-user-liker@example.com")
    headers = _auth_headers(tokens)

    article_id = await _create_article(client, headers)
    await client.post(f"/api/v1/articles/{article_id}/like", headers=headers)

    # find user id
    me = await client.get("/api/v1/auth/me", headers=headers)
    user_id = me.json()["id"]

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    response = await client.delete(f"/api/v1/users/{user_id}", headers=admin_headers)
    assert response.status_code == 204, response.text

    result = await test_session.execute(
        select(Like).where(Like.user_id == user_id)
    )
    assert result.scalars().first() is None
