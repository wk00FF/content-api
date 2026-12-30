from httpx import AsyncClient, Response

from tests.helpers import _auth_headers, _login, _register

PNG_BYTES = b"\x89PNG\r\n\x1a\n"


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
