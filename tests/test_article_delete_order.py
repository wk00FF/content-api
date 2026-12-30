from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.main import app
from app.models.article import Article
from tests.helpers import _auth_headers, _login
from tests.test_article_covers import _create_article, _upload_cover


async def _upload_cover_for_article(
    client: AsyncClient,
    article_id: int,
    email: str,
) -> tuple[str, dict]:
    tokens = await _login(client, email)
    headers = _auth_headers(tokens)
    response = await _upload_cover(client, article_id, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["cover_url"], headers


def _cover_path(cover_url: str) -> Path:
    return Path("uploads/covers") / cover_url.rsplit("/", 1)[-1]


@pytest.mark.asyncio
async def test_delete_article_cover_success_commits_before_unlink(
    client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    article = await _create_article(client, "cover-order@example.com", "Order cover")
    cover_url, headers = await _upload_cover_for_article(
        client, article["id"], "cover-order@example.com"
    )
    file_path = _cover_path(cover_url)
    assert file_path.exists()

    response = await client.delete(f"/api/v1/articles/{article['id']}/cover", headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["cover_url"] is None
    assert not file_path.exists()

    article_in_db = await test_session.get(Article, article["id"])
    assert article_in_db is not None
    assert article_in_db.cover_url is None


@pytest.mark.asyncio
async def test_delete_article_success_commits_before_unlink(
    client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    article = await _create_article(client, "article-order@example.com", "Order article")
    cover_url, headers = await _upload_cover_for_article(
        client, article["id"], "article-order@example.com"
    )
    file_path = _cover_path(cover_url)
    assert file_path.exists()

    response = await client.delete(f"/api/v1/articles/{article['id']}", headers=headers)

    assert response.status_code == 204
    assert not file_path.exists()

    article_in_db = await test_session.get(Article, article["id"])
    assert article_in_db is None


@pytest.mark.asyncio
async def test_delete_article_cover_commit_failure_keeps_file(
    test_session: AsyncSession,
    monkeypatch,
) -> None:
    async def override_get_db():
        yield test_session

    app.dependency_overrides[get_db] = override_get_db

    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            article = await _create_article(client, "cover-fail@example.com", "Fail cover")
            cover_url, headers = await _upload_cover_for_article(
                client, article["id"], "cover-fail@example.com"
            )
            file_path = _cover_path(cover_url)
            assert file_path.exists()

            original_commit = test_session.commit

            async def failing_commit() -> None:
                raise RuntimeError("commit failed")

            monkeypatch.setattr(test_session, "commit", failing_commit)

            response = await client.delete(
                f"/api/v1/articles/{article['id']}/cover", headers=headers
            )

            assert response.status_code == 500
            assert file_path.exists()

            monkeypatch.setattr(test_session, "commit", original_commit)
            await test_session.rollback()

            article_in_db = await test_session.get(Article, article["id"])
            assert article_in_db is not None
            assert article_in_db.cover_url == cover_url
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_delete_article_commit_failure_keeps_file(
    test_session: AsyncSession,
    monkeypatch,
) -> None:
    async def override_get_db():
        yield test_session

    app.dependency_overrides[get_db] = override_get_db

    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            article = await _create_article(client, "article-fail@example.com", "Fail article")
            cover_url, headers = await _upload_cover_for_article(
                client, article["id"], "article-fail@example.com"
            )
            file_path = _cover_path(cover_url)
            assert file_path.exists()

            original_commit = test_session.commit

            async def failing_commit() -> None:
                raise RuntimeError("commit failed")

            monkeypatch.setattr(test_session, "commit", failing_commit)

            response = await client.delete(
                f"/api/v1/articles/{article['id']}", headers=headers
            )

            assert response.status_code == 500
            assert file_path.exists()

            monkeypatch.setattr(test_session, "commit", original_commit)
            await test_session.rollback()

            article_in_db = await test_session.get(Article, article["id"])
            assert article_in_db is not None
            assert article_in_db.cover_url == cover_url
    finally:
        app.dependency_overrides.clear()