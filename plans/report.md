# Технический отчёт: content-api (read-only анализ)

## 1. Текущая архитектура

- **Стек:** FastAPI (async) + SQLAlchemy 2.0 async + PostgreSQL 15 + Redis (кэш + Pub/Sub) + Alembic + Pydantic v2 + JWT (pyjwt) + passlib[bcrypt].
- **Структура:** `app/main.py` (lifespan, CORS, routers, static uploads, metrics, exception handler), `app/config.py` (pydantic-settings), `app/database.py` (async engine/session), `app/security.py` (JWT, bcrypt), `app/dependencies.py` (get_current_user, get_current_user_optional, get_current_superuser), `app/cache.py` (Redis), `app/events.py` (publish_event, pubsub listener), `app/ws.py` (ConnectionManager, WS endpoints), `app/startup.py` (admin bootstrap), `app/models/*`, `app/schemas/*`, `app/routers/*`, `app/utils/slug.py`.
- **Модели:** User, Article, Category, Tag, Comment (nested: parent_id/root_id/depth), Like (polymorphic article/comment). Связи: User→Article/Comment/Like; Article→Category/User/Tag/Comment/Like; Comment→Article/User/parent/replies/Like.
- **API:** REST под `/api/v1` (auth, articles, categories, tags, comments, users) + WS `/ws/*` + `/health`, `/metrics`, `/uploads`.
- **Тесты:** pytest + httpx + aiosqlite + fakeredis. Покрытие CRUD, auth, comments tree, likes, events, ws manager.

## 2. Сильные стороны

- Полностью async стек (SQLAlchemy 2.0 async, asyncpg, redis.asyncio).
- Pydantic v2 с `ConfigDict(from_attributes=True)`, типизация.
- Alembic миграции с naming convention, `compare_type=True`.
- JWT access/refresh с типом токена, bcrypt.
- RBAC: superuser checks, owner checks.
- Redis кэш с graceful degradation (try/except).
- WebSocket + Redis Pub/Sub для real-time.
- Тесты с fakeredis и in-memory SQLite, good coverage.
- Docker multi-stage, non-root user, healthchecks.
- CI: ruff, mypy, pytest.

## 3. Критические проблемы (исправить в первую очередь)

### 3.1. Секреты по умолчанию в конфиге
- **Файл:** `app/config.py`, `Settings.secret_key` default `"change-me-in-production"`, `cors_origins` default `["*"]`.
- **Проблема:** Валидатор только проверяет production. В local/dev с дефолтным ключом JWT подделывается тривиально. CORS `*` с `allow_credentials=True` — браузеры отклоняют, но это всё равно небезопасно.
- **Решение:** Сделать `secret_key` обязательным (без дефолта) или генерировать случайный при старте в dev; ограничить CORS origins.

### 3.2. Пароль админа в .env.example
- **Файл:** `.env.example`, `ADMIN_PASSWORD=change-me-admin-password`.
- **Проблема:** Слабый дефолт, может попасть в прод.
- **Решение:** Убрать дефолт, требовать установку.

### 3.3. Загрузка файлов без валидации имени/расширения
- **Файл:** `app/routers/users.py`, `upload_avatar` — `ext = file.filename.split(".")[-1].lower()` без проверки; `app/routers/articles.py`, `_save_cover` — ext из suffix, но запись синхронная `open(...).write` в async функции.
- **Проблема:** Path traversal через filename (например `../../etc/passwd`), блокировка event loop при записи файла.
- **Решение:** Валидировать ext по whitelist, использовать `aiofiles` или `run_in_executor`.

### 3.4. CORS с credentials и wildcard
- **Файл:** `app/main.py`, `allow_origins=settings.cors_origins` (default `["*"]`), `allow_credentials=True`.
- **Проблема:** Невалидная комбинация для браузеров; потенциальная утечка.
- **Решение:** Запретить `*` при credentials, требовать явный список.

### 3.5. Отсутствие rate limiting на auth endpoints
- **Файл:** `app/routers/auth.py` (login, register, refresh).
- **Проблема:** Brute-force паролей, спам регистраций.
- **Решение:** Добавить slowapi или middleware с Redis.

### 3.6. WebSocket без обязательной аутентификации на публичных каналах
- **Файл:** `app/ws.py`, `ws_article`, `ws_articles`, `ws_categories`, `ws_tags` — token опционален, при отсутствии токена соединение принимается без проверки.
- **Проблема:** Любой может подписаться на события (утечка данных). `ws_users` требует токен и superuser — ок.
- **Решение:** Решить политику: либо требовать токен везде, либо документировать публичность.

### 3.7. PubSub listener не переподключается при сбое Redis
- **Файл:** `app/events.py`, `_listen` — при исключении логирует и завершается, задача умирает.
- **Проблема:** После сбоя Redis real-time перестаёт работать до рестарта.
- **Решение:** Добавить retry loop с backoff.

### 3.8. `get_current_user` с `auto_error=False` и `token: Annotated[str, ...]`
- **Файл:** `app/dependencies.py`, `get_current_user` — token тип `str` (не Optional), но oauth2_scheme с auto_error=False возвращает None при отсутствии. При None `decode_token(None)` бросит, поймается как PyJWTError → 401. Работает, но тип некорректен.
- **Решение:** Изменить тип на `str | None`.

## 4. Архитектурные недостатки

### 4.1. Дублирование логики like-counts
- **Файлы:** `app/routers/articles.py` (`_apply_like_counts`, `_apply_like_counts_many`) и `app/routers/comments.py` (аналогичные).
- **Проблема:** Дублирование кода.
- **Решение:** Вынести в `app/utils/likes.py` или сервисный слой.

### 4.2. Отсутствие сервисного слоя
- **Файлы:** роутеры содержат бизнес-логику (создание статей, комментариев, лайков).
- **Проблема:** Сложно тестировать, дублирование.
- **Решение:** Ввести `app/services/` для бизнес-логики.

### 4.3. `likes_count` и `is_liked` как атрибуты модели (не колонки)
- **Файл:** `app/models/article.py` (строки 55-56), `app/models/comment.py` (58-59).
- **Проблема:** Мутируемые атрибуты на ORM-объекте, не персистятся, путаница.
- **Решение:** Использовать отдельные DTO/схемы или вычислять в сервисе.

### 4.4. `Category.articles` и `Tag.articles` с cascade delete-orphan
- **Файл:** `app/models/category.py` (24-26), `app/models/tag.py` (24-26).
- **Проблема:** Удаление категории/тега удаляет все статьи (cascade all, delete-orphan). Это может быть нежелательно.
- **Решение:** Пересмотреть семантику: SET NULL для category, разрыв связи для tags.

### 4.5. `User.articles` cascade delete-orphan
- **Файл:** `app/models/user.py` (31-33).
- **Проблема:** Удаление пользователя удаляет все его статьи.
- **Решение:** Решить политику (soft delete или reassign).

### 4.6. Отсутствие индексов на FK
- **Файл:** модели — `Article.category_id`, `Article.user_id`, `Comment.article_id`, `Comment.user_id`, `Comment.parent_id`, `Comment.root_id` без явных индексов (кроме likes).
- **Проблема:** Медленные JOIN/filter.
- **Решение:** Добавить `index=True` или `Index`.

### 4.7. `Comment.depth` cap через `min(parent.depth + 1, 5)` в коде, но нет constraint в БД
- **Файл:** `app/routers/comments.py`, `create_reply` (строка 349).
- **Проблема:** Глубина не ограничена на уровне БД.
- **Решение:** Добавить CheckConstraint.

## 5. Проблемы производительности

### 5.1. N+1 в list_articles
- **Файл:** `app/routers/articles.py`, `list_articles` — `selectinload(Article.comments)`, `selectinload(Article.likes)` загружают все комментарии/лайки для каждой статьи.
- **Проблема:** Большой объём данных при листинге.
- **Решение:** Загружать только counts (subquery) или отдельный endpoint.

### 5.2. Синхронная запись файлов в async
- **Файл:** `app/routers/articles.py` `_save_cover`, `app/routers/users.py` `upload_avatar` — `with open(..., "wb")`.
- **Проблема:** Блокирует event loop.
- **Решение:** `aiofiles` или `run_in_executor`.

### 5.3. `delete_pattern` использует scan_iter
- **Файл:** `app/cache.py`, `delete_pattern`.
- **Проблема:** O(N) по ключам Redis, блокирует.
- **Решение:** Использовать Redis Sets/Tags или SCAN с batch.

### 5.4. Кэш `articles:list:default` хранит сериализованный Page с is_liked=False
- **Файл:** `app/routers/articles.py`, `list_articles` (строки 243-293).
- **Проблема:** При кэше is_liked перезаписывается для текущего пользователя, но кэш общий — возможна утечка состояния лайка между пользователями (хотя код пытается пересчитать). Также кэш не инвалидируется при лайках (delete_pattern вызывается в like_article).
- **Решение:** Кэшировать без user-specific полей, применять is_liked после.

### 5.5. `get_article_or_404` с `populate_existing=True` и selectinload всех связей
- **Файл:** `app/routers/articles.py`, `get_article_or_404`.
- **Проблема:** Тяжёлый запрос для каждого get.
- **Решение:** Разделить lightweight/detail endpoints.

## 6. Дублирование и избыточность

- `_apply_like_counts` / `_apply_like_counts_many` дублируются в articles.py и comments.py.
- `_unauthorized` дублируется в auth.py и dependencies.py.
- `allowed_types`/`ALLOWED_COVER_TYPES` дублируются.
- `UPLOAD_DIR` определяется в main.py, articles.py, users.py.
- `DbSession` определяется в dependencies.py и auth.py.

## 7. Технический долг

- `likes_count: int = 0` и `is_liked: bool = False` на ORM-моделях — не колонки, но выглядят как поля.
- `CommentResponse._ensure_replies` model_validator с `hasattr(data, "__table__")` — хрупкая логика.
- `assert comment is not None` в update_comment — не для продакшена.
- Отсутствие `__repr__` на моделях (не критично).
- `Category.articles` cascade delete-orphan может удалить статьи.
- Тесты используют `create_all` вместо миграций — расхождение с продом.
- CI не поднимает Postgres/Redis — тесты на SQLite/fakeredis, не проверяют реальные БД.
- `.env.example` содержит `REDIS_URL` для докера по умолчанию, путаница для локального запуска.
- `docker-compose.yml` монтирует `./uploads:/app/uploads` и `uploads_data:/app/uploads_data` — дублирование volume.

## 8. Предложения по улучшению

1. Ввести сервисный слой (`app/services/`) для бизнес-логики.
2. Вынести общие утилиты (like-counts, unauthorized, upload validation) в `app/utils/`.
3. Добавить индексы на FK.
4. Добавить rate limiting (slowapi + Redis).
5. Добавить aiofiles для загрузки файлов.
6. Добавить retry в pubsub listener.
7. Разделить кэш на user-agnostic и user-specific.
8. Добавить CheckConstraint на depth.
9. Пересмотреть cascade policies (category/tag/user → articles).
10. Добавить интеграционные тесты с реальным Postgres/Redis в CI.
11. Добавить healthcheck для Redis.
12. Добавить логирование запросов (middleware).
13. Добавить OpenAPI tags/descriptions.
14. Рассмотреть refresh token rotation / blacklist.

## 9. Итог

Проект в целом хорошо структурирован, async, типизирован, с тестами. Основные риски: безопасность (секреты по умолчанию, CORS, загрузка файлов), производительность (N+1, синхронная запись файлов), архитектура (дублирование, отсутствие сервисного слоя). Критические проблемы перечислены в разделе 3.
