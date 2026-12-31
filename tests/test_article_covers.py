import asyncio
import builtins
import json
from pathlib import Path

from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import cache
from app.config import settings
from app.database import get_db
from app.main import app
from app.models.article import Article
from tests.helpers import _auth_headers, _login, _register

PNG_BYTES = b"\x89PNG\r\n\x1a\n"

COVER_DIR = Path(settings.upload_dir) / "covers"


async def _create_article(client: AsyncClient, email: str, title: str) -> dict:
    await _register(client, email)
    tokens = await _login(client, email)
    response = await client.post(
        "/api/v1/articles/",
        json={"title": title},
        headers=_auth_headers(tokens),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _upload_cover(
    client: AsyncClient,
    article_id: int,
    *,
    filename: str = "cover.png",
    content: bytes = PNG_BYTES,
    content_type: str = "image/png",
    headers: dict | None = None,
) -> Response:
    return await client.post(
        f"/api/v1/articles/{article_id}/cover",
        files={"file": (filename, content, content_type)},
        headers=headers or {},
    )


async def test_upload_cover_valid_returns_200_and_cover_url(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-owner@example.com", "With cover")
    headers = _auth_headers(await _login(client, "cover-owner@example.com"))

    response = await _upload_cover(client, article["id"], headers=headers)

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["cover_url"] is not None
    assert data["cover_url"].startswith("/uploads/covers/")
    assert data["cover_url"].endswith(".png")

    # the stored URL is served by static mounting
    file_response = await client.get(data["cover_url"])
    assert file_response.status_code == 200
    assert file_response.content == PNG_BYTES

    # GET article returns cover_url too
    article_response = await client.get(f"/api/v1/articles/{article['id']}")
    assert article_response.status_code == 200
    assert article_response.json()["cover_url"] == data["cover_url"]

    # list endpoint also returns it
    list_response = await client.get("/api/v1/articles/")
    assert list_response.status_code == 200
    listed = next(
        item for item in list_response.json()["items"] if item["id"] == article["id"]
    )
    assert listed["cover_url"] == data["cover_url"]


async def test_upload_cover_jpeg_and_webp_accepted(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-types@example.com", "Types")
    headers = _auth_headers(await _login(client, "cover-types@example.com"))

    cases = [
        ("photo.jpg", "image/jpeg", ".jpeg"),
        ("photo.jpeg", "image/jpeg", ".jpeg"),
        ("photo.webp", "image/webp", ".webp"),
    ]
    for filename, content_type, expected_suffix in cases:
        response = await _upload_cover(
            client,
            article["id"],
            filename=filename,
            content_type=content_type,
            headers=headers,
        )
        assert response.status_code == 200, response.text
        cover_url = response.json()["cover_url"]
        # .jpg and .jpeg are stored with the .jpeg extension
        assert cover_url.endswith(expected_suffix)


async def test_upload_cover_invalid_type_returns_415(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-badtype@example.com", "Bad type")
    headers = _auth_headers(await _login(client, "cover-badtype@example.com"))

    response = await _upload_cover(
        client,
        article["id"],
        filename="document.pdf",
        content=b"%PDF-1.4",
        content_type="application/pdf",
        headers=headers,
    )

    assert response.status_code == 415
    # cover_url stays null
    article_response = await client.get(f"/api/v1/articles/{article['id']}")
    assert article_response.json()["cover_url"] is None


async def test_upload_cover_too_large_returns_413(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-large@example.com", "Too large")
    headers = _auth_headers(await _login(client, "cover-large@example.com"))

    large_content = b"x" * (5 * 1024 * 1024 + 1)
    response = await _upload_cover(
        client,
        article["id"],
        content=large_content,
        content_type="image/png",
        headers=headers,
    )

    assert response.status_code == 413


async def test_upload_cover_exactly_5mb_returns_200(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-exact@example.com", "Exact 5MB")
    headers = _auth_headers(await _login(client, "cover-exact@example.com"))

    exact_content = b"x" * (5 * 1024 * 1024)
    response = await _upload_cover(
        client,
        article["id"],
        content=exact_content,
        content_type="image/png",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["cover_url"].startswith("/uploads/covers/")

    file_path = _cover_path(data["cover_url"])
    assert file_path.exists()
    assert file_path.stat().st_size == 5 * 1024 * 1024


async def test_upload_cover_disk_write_error_removes_partial_file(
    client: AsyncClient,
    monkeypatch,
) -> None:
    article = await _create_article(
        client, "cover-diskerr@example.com", "Disk error"
    )
    headers = _auth_headers(await _login(client, "cover-diskerr@example.com"))

    original_open = builtins.open

    class FailingWriter:
        def __init__(self, file_path: str):
            self._file_path = file_path
            self._written = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def write(self, data: bytes) -> int:
            if not self._written:
                self._written = True
                # Сначала реально пишем часть данных на диск
                with original_open(self._file_path, "wb") as f:
                    f.write(data)
            raise OSError("disk write failed")

    def fake_open(file, mode="r", *args, **kwargs):
        if mode == "wb" and str(file).endswith(".png"):
            return FailingWriter(file_path=str(file))
        return original_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fake_open)

    before = set(COVER_DIR.glob(f"{article['id']}-*.png")) if COVER_DIR.exists() else set()

    try:
        await _upload_cover(
            client,
            article["id"],
            content=PNG_BYTES,
            content_type="image/png",
            headers=headers,
        )
    except OSError:
        pass

    # Aucun fichier partiel ne doit rester sur le disque.
    after = set(COVER_DIR.glob(f"{article['id']}-*.png")) if COVER_DIR.exists() else set()
    assert after == before, f"Partial files remain: {after - before}"


async def test_upload_cover_non_owner_returns_403(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-owner2@example.com", "Protected")

    await _register(client, "cover-intruder@example.com")
    intruder_headers = _auth_headers(
        await _login(client, "cover-intruder@example.com")
    )

    response = await _upload_cover(client, article["id"], headers=intruder_headers)

    assert response.status_code == 403
    # original cover_url remains null
    article_response = await client.get(f"/api/v1/articles/{article['id']}")
    assert article_response.json()["cover_url"] is None


async def test_upload_cover_admin_can_upload(
    client: AsyncClient,
    admin_token: str,
) -> None:
    article = await _create_article(client, "cover-admin@example.com", "Admin cover")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    response = await _upload_cover(client, article["id"], headers=admin_headers)

    assert response.status_code == 200, response.text
    assert response.json()["cover_url"] is not None


async def test_upload_cover_not_found_returns_404(
    client: AsyncClient,
) -> None:
    await _register(client, "cover-missing@example.com")
    headers = _auth_headers(await _login(client, "cover-missing@example.com"))

    response = await _upload_cover(client, 999999, headers=headers)

    assert response.status_code == 404


async def test_upload_cover_without_auth_returns_401(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-noauth@example.com", "No auth")

    # anonymous request: no Authorization header at all
    response = await client.post(
        f"/api/v1/articles/{article['id']}/cover",
        files={"file": ("cover.png", PNG_BYTES, "image/png")},
    )

    assert response.status_code == 401


async def test_cover_url_null_before_upload(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-null@example.com", "No cover")

    response = await client.get(f"/api/v1/articles/{article['id']}")

    assert response.status_code == 200
    assert response.json()["cover_url"] is None


async def test_delete_cover_success(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-del@example.com", "Delete cover")
    headers = _auth_headers(await _login(client, "cover-del@example.com"))

    upload = await _upload_cover(client, article["id"], headers=headers)
    assert upload.status_code == 200
    cover_url = upload.json()["cover_url"]

    response = await client.delete(
        f"/api/v1/articles/{article['id']}/cover", headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["cover_url"] is None

    # file is removed from disk
    file_response = await client.get(cover_url)
    assert file_response.status_code == 404

    # GET article reflects null
    article_response = await client.get(f"/api/v1/articles/{article['id']}")
    assert article_response.json()["cover_url"] is None


async def test_delete_cover_without_cover_returns_200(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-delnone@example.com", "No cover")
    headers = _auth_headers(await _login(client, "cover-delnone@example.com"))

    response = await client.delete(
        f"/api/v1/articles/{article['id']}/cover", headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["cover_url"] is None


async def test_delete_cover_non_owner_returns_403(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-delowner@example.com", "Protected")

    await _register(client, "cover-delintruder@example.com")
    intruder_headers = _auth_headers(
        await _login(client, "cover-delintruder@example.com")
    )

    # upload as owner first
    owner_headers = _auth_headers(await _login(client, "cover-delowner@example.com"))
    await _upload_cover(client, article["id"], headers=owner_headers)

    response = await client.delete(
        f"/api/v1/articles/{article['id']}/cover", headers=intruder_headers
    )

    assert response.status_code == 403


async def test_delete_cover_admin_can_delete(
    client: AsyncClient,
    admin_token: str,
) -> None:
    article = await _create_article(client, "cover-deladmin@example.com", "Admin del")
    owner_headers = _auth_headers(await _login(client, "cover-deladmin@example.com"))
    await _upload_cover(client, article["id"], headers=owner_headers)

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    response = await client.delete(
        f"/api/v1/articles/{article['id']}/cover", headers=admin_headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["cover_url"] is None


async def test_delete_cover_not_found_returns_404(
    client: AsyncClient,
) -> None:
    await _register(client, "cover-delmissing@example.com")
    headers = _auth_headers(await _login(client, "cover-delmissing@example.com"))

    response = await client.delete("/api/v1/articles/999999/cover", headers=headers)

    assert response.status_code == 404


async def test_delete_cover_without_auth_returns_401(
    client: AsyncClient,
) -> None:
    article = await _create_article(client, "cover-delnoauth@example.com", "No auth")

    response = await client.delete(f"/api/v1/articles/{article['id']}/cover")

    assert response.status_code == 401


def _cover_path(cover_url: str) -> Path:
    return Path("uploads/covers") / cover_url.rsplit("/", 1)[-1]


async def _override_get_db_for_session(test_session: AsyncSession):
    async def override_get_db():
        yield test_session

    app.dependency_overrides[get_db] = override_get_db


async def test_upload_cover_replaces_and_deletes_old_file(
    client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    article = await _create_article(client, "cover-replace@example.com", "Replace cover")
    headers = _auth_headers(await _login(client, "cover-replace@example.com"))

    first_upload = await _upload_cover(
        client, article["id"], filename="cover1.png", content=PNG_BYTES, headers=headers
    )
    assert first_upload.status_code == 200
    first_cover_url = first_upload.json()["cover_url"]
    file_path = _cover_path(first_cover_url)
    assert file_path.exists()

    second_upload = await _upload_cover(
        client, article["id"], filename="cover2.png", content=PNG_BYTES, headers=headers
    )
    assert second_upload.status_code == 200
    second_cover_url = second_upload.json()["cover_url"]
    assert second_cover_url != first_cover_url

    # старый файл удалён
    assert not file_path.exists()
    # новый файл существует и доступен по static
    new_file_path = _cover_path(second_cover_url)
    assert new_file_path.exists()
    file_response = await client.get(second_cover_url)
    assert file_response.status_code == 200
    assert file_response.content == PNG_BYTES

    article_in_db = await test_session.get(Article, article["id"])
    assert article_in_db is not None
    assert article_in_db.cover_url == second_cover_url


async def test_upload_cover_without_old_cover_keeps_working(
    client: AsyncClient,
) -> None:
    article = await _create_article(
        client, "cover-no-old@example.com", "No old cover"
    )
    headers = _auth_headers(await _login(client, "cover-no-old@example.com"))

    response = await _upload_cover(client, article["id"], headers=headers)

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["cover_url"] is not None
    file_path = _cover_path(data["cover_url"])
    assert file_path.exists()


async def test_upload_cover_commit_failure_keeps_old_file(
    test_session: AsyncSession,
    monkeypatch,
) -> None:
    await _override_get_db_for_session(test_session)

    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            article = await _create_article(
                client, "cover-fail@example.com", "Fail cover"
            )
            headers = _auth_headers(await _login(client, "cover-fail@example.com"))

            first_upload = await _upload_cover(
                client,
                article["id"],
                filename="cover1.png",
                content=PNG_BYTES,
                headers=headers,
            )
            assert first_upload.status_code == 200
            first_cover_url = first_upload.json()["cover_url"]
            file_path = _cover_path(first_cover_url)
            assert file_path.exists()

            original_commit = test_session.commit

            async def failing_commit() -> None:
                raise RuntimeError("commit failed")

            monkeypatch.setattr(test_session, "commit", failing_commit)

            response = await _upload_cover(
                client,
                article["id"],
                filename="cover2.png",
                content=PNG_BYTES,
                headers=headers,
            )

            assert response.status_code == 500
            # старый файл остался нетронутым
            assert file_path.exists()

            monkeypatch.setattr(test_session, "commit", original_commit)
            await test_session.rollback()

            article_in_db = await test_session.get(Article, article["id"])
            assert article_in_db is not None
            assert article_in_db.cover_url == first_cover_url
    finally:
        app.dependency_overrides.clear()


async def _get_pubsub_event(pubsub, timeout: float = 5.0) -> dict | None:
    """Ждёт первое событие pmessage из pubsub и возвращает распарсенный JSON."""
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            return None
        try:
            message = await asyncio.wait_for(
                pubsub.get_message(timeout=remaining), timeout=remaining
            )
        except TimeoutError:
            return None
        if message is None:
            continue
        if message["type"] == "pmessage":
            data = message["data"]
            if isinstance(data, (bytes, bytearray)):
                data = data.decode()
            return json.loads(data)


async def _collect_events(pubsub, count: int, timeout: float = 5.0) -> list[dict]:
    """Собирает ровно count событий из pubsub."""
    events: list[dict] = []
    while len(events) < count:
        event = await _get_pubsub_event(pubsub, timeout=timeout)
        if event is None:
            break
        events.append(event)
    return events


async def _subscribe_both_channels(article_id: int):
    """Подписывается на ws:articles и ws:article:{id}, возвращает pubsub."""
    pubsub = cache.redis_client.pubsub()
    await pubsub.psubscribe("ws:articles")
    await pubsub.psubscribe(f"ws:article:{article_id}")
    return pubsub


async def _wait_for_event(
    pubsub,
    event_type: str,
    timeout: float = 5.0,
) -> dict | None:
    """Ждёт событие нужного типа, пропуская служебные сообщения."""
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            return None
        event = await _get_pubsub_event(pubsub, timeout=remaining)
        if event is None:
            return None
        if event.get("type") == event_type:
            return event


async def test_upload_cover_publishes_to_articles_and_article_channel(
    client: AsyncClient,
) -> None:
    """Загрузка обложки публикует article_cover_updated в оба канала."""
    article = await _create_article(client, "cover-events-up@example.com", "Cover events")
    headers = _auth_headers(await _login(client, "cover-events-up@example.com"))

    pubsub = await _subscribe_both_channels(article["id"])
    try:
        response = await _upload_cover(client, article["id"], headers=headers)
        assert response.status_code == 200, response.text

        articles_event = await _wait_for_event(pubsub, "article_cover_updated")
        article_event = await _wait_for_event(pubsub, "article_cover_updated")

        assert articles_event is not None
        assert article_event is not None
        assert articles_event["type"] == "article_cover_updated"
        assert article_event["type"] == "article_cover_updated"
        assert articles_event["data"] == article_event["data"]
        assert articles_event["data"]["id"] == article["id"]
        assert articles_event["data"]["cover_url"] == response.json()["cover_url"]
    finally:
        await pubsub.aclose()


async def test_delete_cover_publishes_to_articles_and_article_channel(
    client: AsyncClient,
) -> None:
    """Удаление обложки публикует article_cover_deleted в оба канала."""
    article = await _create_article(client, "cover-events-del@example.com", "Cover delete events")
    headers = _auth_headers(await _login(client, "cover-events-del@example.com"))

    upload = await _upload_cover(client, article["id"], headers=headers)
    assert upload.status_code == 200, upload.text

    pubsub = await _subscribe_both_channels(article["id"])
    try:
        response = await client.delete(
            f"/api/v1/articles/{article['id']}/cover", headers=headers
        )
        assert response.status_code == 200, response.text

        articles_event = await _wait_for_event(pubsub, "article_cover_deleted")
        article_event = await _wait_for_event(pubsub, "article_cover_deleted")

        assert articles_event is not None
        assert article_event is not None
        assert articles_event["type"] == "article_cover_deleted"
        assert article_event["type"] == "article_cover_deleted"
        assert articles_event["data"] == article_event["data"]
        assert articles_event["data"]["id"] == article["id"]
        assert articles_event["data"]["cover_url"] is None
    finally:
        await pubsub.aclose()
