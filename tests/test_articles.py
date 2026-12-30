import asyncio

import pytest
from httpx import AsyncClient

from app.cache import delete_cache
from tests.helpers import _auth_headers, _login, _register


@pytest.mark.asyncio
async def test_article_crud(client):
    # empty list
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}

    # create without token -> 401
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "category_id": 9999},
    )
    assert r.status_code == 401

    # create with non-existent category/tag -> 404
    await _register(client, "owner@example.com")
    tokens = await _login(client, "owner@example.com")
    headers = _auth_headers(tokens)

    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "category_id": 9999},
        headers=headers,
    )
    assert r.status_code == 404
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "T", "tag_ids": [9999]},
        headers=headers,
    )
    assert r.status_code == 404

    # create
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Hello", "content": "world"},
        headers=headers,
    )
    assert r.status_code == 201
    art = r.json()
    assert art["title"] == "Hello"
    assert art["slug"] == "hello"
    assert art["user"]["email"] == "owner@example.com"
    # author id must equal the authenticated user id
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["id"] == art["user"]["id"]
    aid = art["id"]

    # duplicate slug -> auto-suffixed "hello-2"
    r = await client.post(
        "/api/v1/articles/", json={"title": "Hello"}, headers=headers
    )
    assert r.status_code == 201
    assert r.json()["slug"] == "hello-2"

    # get
    r = await client.get(f"/api/v1/articles/{aid}")
    assert r.status_code == 200
    assert r.json()["title"] == "Hello"

    # get not found
    r = await client.get("/api/v1/articles/9999")
    assert r.status_code == 404

    # PUT update title, content
    r = await client.put(
        f"/api/v1/articles/{aid}",
        json={"title": "Updated", "content": "new"},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["title"] == "Updated"
    assert r.json()["slug"] == "updated"
    assert r.json()["content"] == "new"

    # PUT reset category_id to null, user_id ignored
    r = await client.put(
        f"/api/v1/articles/{aid}",
        json={
            "title": "Updated",
            "content": "new",
            "category_id": None,
            "user_id": None,
        },
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["category"] is None
    assert r.json()["user"]["email"] == "owner@example.com"

    # PUT not found
    r = await client.put(
        "/api/v1/articles/9999", json={"title": "X", "content": "c"}, headers=headers
    )
    assert r.status_code == 404

    # empty title -> 422
    r = await client.post("/api/v1/articles/", json={"title": ""}, headers=headers)
    assert r.status_code == 422

    # DELETE
    r = await client.delete(f"/api/v1/articles/{aid}", headers=headers)
    assert r.status_code == 204

    # subsequent GET -> 404
    r = await client.get(f"/api/v1/articles/{aid}")
    assert r.status_code == 404

    # DELETE not found
    r = await client.delete(f"/api/v1/articles/{aid}", headers=headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_article_isolation(client):
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


@pytest.mark.asyncio
async def test_article_requires_auth_for_write(client: AsyncClient) -> None:
    r = await client.post("/api/v1/articles/", json={"title": "No auth"})
    assert r.status_code == 401

    r = await client.put("/api/v1/articles/1", json={"title": "No auth"})
    assert r.status_code == 401

    r = await client.delete("/api/v1/articles/1")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_article_owner_can_update_and_delete(client: AsyncClient) -> None:
    await _register(client, "owner2@example.com")
    tokens = await _login(client, "owner2@example.com")
    headers = _auth_headers(tokens)

    created = await client.post(
        "/api/v1/articles/",
        json={"title": "Mine"},
        headers=headers,
    )
    assert created.status_code == 201
    article_id = created.json()["id"]

    updated = await client.put(
        f"/api/v1/articles/{article_id}",
        json={"title": "Mine updated"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Mine updated"

    deleted = await client.delete(f"/api/v1/articles/{article_id}", headers=headers)
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_article_non_owner_cannot_update_or_delete(client: AsyncClient) -> None:
    await _register(client, "owner3@example.com")
    owner_tokens = await _login(client, "owner3@example.com")

    created = await client.post(
        "/api/v1/articles/",
        json={"title": "Not mine"},
        headers=_auth_headers(owner_tokens),
    )
    assert created.status_code == 201
    article_id = created.json()["id"]

    await _register(client, "intruder@example.com")
    intruder_tokens = await _login(client, "intruder@example.com")
    intruder_headers = _auth_headers(intruder_tokens)

    r = await client.put(
        f"/api/v1/articles/{article_id}",
        json={"title": "Hacked"},
        headers=intruder_headers,
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "Not enough permissions"

    r = await client.delete(f"/api/v1/articles/{article_id}", headers=intruder_headers)
    assert r.status_code == 403

    # article still exists and unchanged
    r = await client.get(f"/api/v1/articles/{article_id}")
    assert r.status_code == 200
    assert r.json()["title"] == "Not mine"


@pytest.mark.asyncio
async def test_article_superuser_can_update_and_delete(
    client: AsyncClient, admin_token: str
) -> None:
    await _register(client, "owner4@example.com")
    owner_tokens = await _login(client, "owner4@example.com")

    created = await client.post(
        "/api/v1/articles/",
        json={"title": "Admin target"},
        headers=_auth_headers(owner_tokens),
    )
    assert created.status_code == 201
    article_id = created.json()["id"]

    r = await client.put(
        f"/api/v1/articles/{article_id}",
        json={"title": "Admin updated"},
        headers=_auth_headers({"access_token": admin_token}),
    )
    assert r.status_code == 200
    assert r.json()["title"] == "Admin updated"

    r = await client.delete(
        f"/api/v1/articles/{article_id}",
        headers=_auth_headers({"access_token": admin_token}),
    )
    assert r.status_code == 204


@pytest.mark.asyncio
async def test_articles_pagination(client):
    await _register(client, "pag@example.com")
    tokens = await _login(client, "pag@example.com")
    headers = _auth_headers(tokens)

    # empty list
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}

    # create 3 articles
    for i in range(3):
        r = await client.post(
            "/api/v1/articles/",
            json={"title": f"Article {i}", "content": f"content {i}"},
            headers=headers,
        )
        assert r.status_code == 201

    # total=3, limit=2 -> items=2
    r = await client.get("/api/v1/articles/?limit=2")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 3
    assert data["limit"] == 2
    assert data["offset"] == 0
    assert len(data["items"]) == 2

    # offset=2 -> items=1
    r = await client.get("/api/v1/articles/?offset=2")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 3
    assert data["limit"] == 20
    assert data["offset"] == 2
    assert len(data["items"]) == 1

    # limit=0 -> 422
    r = await client.get("/api/v1/articles/?limit=0")
    assert r.status_code == 422

    # limit=101 -> 422
    r = await client.get("/api/v1/articles/?limit=101")
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_filter_by_category_id(
    client: AsyncClient, admin_token: str, regular_token: str
) -> None:
    headers_admin = {"Authorization": f"Bearer {admin_token}"}
    headers_user = {"Authorization": f"Bearer {regular_token}"}

    # создаём 2 категории
    r1 = await client.post(
        "/api/v1/categories/", json={"name": "Tech"}, headers=headers_admin
    )
    assert r1.status_code == 201
    cat_a_id = r1.json()["id"]

    r2 = await client.post(
        "/api/v1/categories/", json={"name": "Science"}, headers=headers_admin
    )
    assert r2.status_code == 201
    cat_b_id = r2.json()["id"]

    # статья в категории A
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Tech article", "content": "tech", "category_id": cat_a_id},
        headers=headers_user,
    )
    assert r.status_code == 201

    # статья в категории B
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Science article", "content": "science", "category_id": cat_b_id},
        headers=headers_user,
    )
    assert r.status_code == 201

    # фильтр по категории A
    r = await client.get(
        f"/api/v1/articles/?category_id={cat_a_id}", headers=headers_user
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["category"]["id"] == cat_a_id


@pytest.mark.asyncio
async def test_filter_by_user_id(
    client: AsyncClient, regular_token: str
) -> None:
    headers_user = {"Authorization": f"Bearer {regular_token}"}

    # регистрируем второго пользователя
    await _register(client, "user2@example.com")
    tokens2 = await _login(client, "user2@example.com")
    headers_user2 = _auth_headers(tokens2)

    # статья от первого пользователя
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Article by user1", "content": "c1"},
        headers=headers_user,
    )
    assert r.status_code == 201
    user1_id = r.json()["user"]["id"]

    # статья от второго пользователя
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Article by user2", "content": "c2"},
        headers=headers_user2,
    )
    assert r.status_code == 201
    user2_id = r.json()["user"]["id"]

    # фильтр по user1
    r = await client.get(
        f"/api/v1/articles/?user_id={user1_id}", headers=headers_user
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert data["items"][0]["user"]["id"] == user1_id

    # фильтр по user2
    r = await client.get(
        f"/api/v1/articles/?user_id={user2_id}", headers=headers_user
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert data["items"][0]["user"]["id"] == user2_id


@pytest.mark.asyncio
async def test_filter_by_tag_id(
    client: AsyncClient, admin_token: str, regular_token: str
) -> None:
    headers_admin = {"Authorization": f"Bearer {admin_token}"}
    headers_user = {"Authorization": f"Bearer {regular_token}"}

    # создаём 2 тега
    r1 = await client.post(
        "/api/v1/tags/", json={"name": "Python"}, headers=headers_admin
    )
    assert r1.status_code == 201
    tag_a_id = r1.json()["id"]

    r2 = await client.post(
        "/api/v1/tags/", json={"name": "Rust"}, headers=headers_admin
    )
    assert r2.status_code == 201
    tag_b_id = r2.json()["id"]

    # статья с тегом A
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Python article", "content": "python", "tag_ids": [tag_a_id]},
        headers=headers_user,
    )
    assert r.status_code == 201

    # статья с тегом B
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Rust article", "content": "rust", "tag_ids": [tag_b_id]},
        headers=headers_user,
    )
    assert r.status_code == 201

    # фильтр по тегу A
    r = await client.get(
        f"/api/v1/articles/?tag_id={tag_a_id}", headers=headers_user
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["tags"][0]["id"] == tag_a_id


@pytest.mark.asyncio
async def test_search_filter(
    client: AsyncClient, regular_token: str
) -> None:
    headers_user = {"Authorization": f"Bearer {regular_token}"}

    # статья с "Python" в title
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Python basics", "content": "intro"},
        headers=headers_user,
    )
    assert r.status_code == 201

    # статья с "Python" в content
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Intro", "content": "Learning Python"},
        headers=headers_user,
    )
    assert r.status_code == 201

    # статья без Python
    r = await client.post(
        "/api/v1/articles/",
        json={"title": "Rust", "content": "safe"},
        headers=headers_user,
    )
    assert r.status_code == 201

    # search="Python" -> 2 статьи
    r = await client.get("/api/v1/articles/?search=Python", headers=headers_user)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2


@pytest.mark.asyncio
async def test_sort_by_title_asc(
    client: AsyncClient, regular_token: str
) -> None:
    headers_user = {"Authorization": f"Bearer {regular_token}"}

    await client.post(
        "/api/v1/articles/",
        json={"title": "Zebra", "content": "z"},
        headers=headers_user,
    )
    await client.post(
        "/api/v1/articles/",
        json={"title": "Alpha", "content": "a"},
        headers=headers_user,
    )
    await client.post(
        "/api/v1/articles/",
        json={"title": "Middle", "content": "m"},
        headers=headers_user,
    )

    r = await client.get(
        "/api/v1/articles/?sort_by=title&order=asc", headers=headers_user
    )
    assert r.status_code == 200
    data = r.json()
    titles = [item["title"] for item in data["items"]]
    assert titles == sorted(titles)


@pytest.mark.asyncio
async def test_sort_by_created_at_desc_default(
    client: AsyncClient, regular_token: str
) -> None:
    headers_user = {"Authorization": f"Bearer {regular_token}"}

    await client.post(
        "/api/v1/articles/",
        json={"title": "Old", "content": "o"},
        headers=headers_user,
    )
    await asyncio.sleep(2)
    await client.post(
        "/api/v1/articles/",
        json={"title": "New", "content": "n"},
        headers=headers_user,
    )

    r = await client.get("/api/v1/articles/", headers=headers_user)
    assert r.status_code == 200
    data = r.json()
    assert data["items"][0]["title"] == "New"
    assert data["items"][1]["title"] == "Old"


@pytest.mark.asyncio
async def test_combined_category_search_sort(
    client: AsyncClient, admin_token: str, regular_token: str
) -> None:
    headers_admin = {"Authorization": f"Bearer {admin_token}"}
    headers_user = {"Authorization": f"Bearer {regular_token}"}

    # категория
    r = await client.post(
        "/api/v1/categories/", json={"name": "Tech"}, headers=headers_admin
    )
    assert r.status_code == 201
    cat_id = r.json()["id"]

    # статья в категории Tech с Python в title
    await client.post(
        "/api/v1/articles/",
        json={
            "title": "Python in Tech",
            "content": "tech content",
            "category_id": cat_id,
        },
        headers=headers_user,
    )

    # статья в категории Tech без Python
    await client.post(
        "/api/v1/articles/",
        json={
            "title": "Rust in Tech",
            "content": "tech content",
            "category_id": cat_id,
        },
        headers=headers_user,
    )

    # статья не в категории Tech с Python
    await client.post(
        "/api/v1/articles/",
        json={"title": "Python elsewhere", "content": "other"},
        headers=headers_user,
    )

    # комбинация: category_id + search + sort
    r = await client.get(
        f"/api/v1/articles/?category_id={cat_id}&search=Python&sort_by=title&order=asc",
        headers=headers_user,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["title"] == "Python in Tech"


@pytest.mark.asyncio
async def test_articles_cache_respects_limit(client: AsyncClient) -> None:
    # create 3 articles via admin? Use regular token fixture not available here; register
    await _register(client, "cache_limit@example.com")
    tokens = await _login(client, "cache_limit@example.com")
    headers = _auth_headers(tokens)

    for i in range(3):
        r = await client.post(
            "/api/v1/articles/",
            json={"title": f"Cache Article {i}", "content": f"content {i}"},
            headers=headers,
        )
        assert r.status_code == 201

    # First request with limit=1 caches result for limit=1
    r1 = await client.get("/api/v1/articles/?limit=1")
    assert r1.status_code == 200
    assert len(r1.json()["items"]) == 1

    # Second request with limit=2 must NOT reuse limit=1 cache
    r2 = await client.get("/api/v1/articles/?limit=2")
    assert r2.status_code == 200
    assert len(r2.json()["items"]) == 2
    assert r2.json()["limit"] == 2


@pytest.mark.asyncio
async def test_is_liked_isolation_between_users_and_anonymous(client: AsyncClient) -> None:
    # регистрируем двух пользователей
    await _register(client, "user_a@example.com")
    tokens_a = await _login(client, "user_a@example.com")
    headers_a = _auth_headers(tokens_a)

    await _register(client, "user_b@example.com")
    tokens_b = await _login(client, "user_b@example.com")
    headers_b = _auth_headers(tokens_b)

    # оба создают статьи
    r = await client.post(
        "/api/v1/articles/", json={"title": "A article", "content": "c"}, headers=headers_a
    )
    assert r.status_code == 201
    article_a_id = r.json()["id"]

    r = await client.post(
        "/api/v1/articles/", json={"title": "B article", "content": "c"}, headers=headers_b
    )
    assert r.status_code == 201
    article_b_id = r.json()["id"]

    # user_a лайкает свою статью
    r = await client.post(f"/api/v1/articles/{article_a_id}/like", headers=headers_a)
    assert r.status_code == 200

    # user_b лайкает свою статью
    r = await client.post(f"/api/v1/articles/{article_b_id}/like", headers=headers_b)
    assert r.status_code == 200

    # user_a запрашивает список: его статья is_liked=True, статья user_b — False
    r = await client.get("/api/v1/articles/", headers=headers_a)
    assert r.status_code == 200
    data_a = r.json()
    by_id = {item["id"]: item["is_liked"] for item in data_a["items"]}
    assert by_id[article_a_id] is True
    assert by_id[article_b_id] is False

    # user_b запрашивает список: его статья is_liked=True, статья user_a — False
    r = await client.get("/api/v1/articles/", headers=headers_b)
    assert r.status_code == 200
    data_b = r.json()
    by_id = {item["id"]: item["is_liked"] for item in data_b["items"]}
    assert by_id[article_b_id] is True
    assert by_id[article_a_id] is False

    # анонимный запрос: все is_liked=False
    r = await client.get("/api/v1/articles/")
    assert r.status_code == 200
    data_anon = r.json()
    for item in data_anon["items"]:
        assert item["is_liked"] is False

    # кэш не должен содержать персональные is_liked: после анонимного запроса
    # user_a получает тот же кэш, но с пересчитанным is_liked для себя
    r = await client.get("/api/v1/articles/", headers=headers_a)
    assert r.status_code == 200
    data_a_again = r.json()
    by_id = {item["id"]: item["is_liked"] for item in data_a_again["items"]}
    assert by_id[article_a_id] is True
    assert by_id[article_b_id] is False


@pytest.fixture
async def count_articles_queries(monkeypatch):
    """Считает вызовы COUNT(*) по таблице статей в AsyncSession.execute."""
    from sqlalchemy.ext.asyncio import AsyncSession

    execute_calls: list[int] = []

    original_execute = AsyncSession.execute

    async def counting(self, statement, *args, **kwargs):
        statement_str = str(statement)
        if "count" in statement_str.lower() and "article" in statement_str.lower():
            execute_calls.append(1)
        return await original_execute(self, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", counting)

    def _reset():
        execute_calls.clear()

    def _calls():
        return len(execute_calls)

    return _reset, _calls


@pytest.mark.asyncio
async def test_list_articles_default_cache_hit_skips_count(
    client: AsyncClient, regular_token: str, count_articles_queries
) -> None:
    """На cache hit для default list COUNT(*) не выполняется."""
    headers = _auth_headers({"access_token": regular_token})

    # первичный запрос — обязателен, чтобы создать кэш default list
    r = await client.get("/api/v1/articles/", headers=headers)
    assert r.status_code == 200

    reset, calls = count_articles_queries
    reset()
    r = await client.get("/api/v1/articles/", headers=headers)
    assert r.status_code == 200
    # COUNT(*) должен не выполняться; допускается только запрос за лайки текущего
    # пользователя (SELECT like.article_id).
    assert calls() == 0


@pytest.mark.asyncio
async def test_list_articles_default_cache_miss_counts_once(
    client: AsyncClient, regular_token: str, count_articles_queries
) -> None:
    """На cache miss для default list COUNT(*) выполняется ровно один раз."""
    headers = _auth_headers({"access_token": regular_token})

    # гарантируем отсутствие кэша перед первым запросом
    await delete_cache("articles:list:default:20")

    reset, calls = count_articles_queries
    reset()
    r = await client.get("/api/v1/articles/", headers=headers)
    assert r.status_code == 200
    # COUNT(*) выполняется ровно один раз (единственный появление в запросе).
    assert calls() == 1
