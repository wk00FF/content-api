![CI](https://github.com/wk00FF/content-api/actions/workflows/ci.yml/badge.svg)

# Content API

REST API + WebSocket на FastAPI для контент-платформы: статьи, категории, теги, пользователи, комментарии (вложенные), лайки и real-time события.
Работает на PostgreSQL, кэширование и Pub/Sub через Redis, метрики через Prometheus, миграции через Alembic, разворачивается через Docker Compose.

## Что это вообще

Бэкенд для контент-платформы (блога). Есть статьи с привязкой к категории, автору и тегам, вложенные комментарии (дерево, до 5 уровней), лайки статей и комментариев, аутентификация по JWT, роли пользователей и полноценный CRUD для каждого справочника. Всё асинхронное, типизированное, с валидацией Pydantic v2.
Дополнительно — WebSocket-каналы и Redis Pub/Sub для интерактивного обновления у всех подключённых клиентов (статьи, комментарии, лайки, пользователи, категории, теги).

## Стек

- **FastAPI** — веб-фреймворк (REST + WebSocket)
- **SQLAlchemy 2.0** (async) — ORM
- **PostgreSQL 15** — база данных
- **Redis** — кэширование и Pub/Sub
- **Pydantic v2** — валидация и сериализация
- **Alembic** — миграции БД
- **JWT (pyjwt)** — аутентификация
- **passlib[bcrypt]** — хеширование паролей
- **python-slugify** — генерация slug
- **python-multipart** — загрузка файлов / формы
- **prometheus-fastapi-instrumentator** — метрики (`/metrics`)
- **fakeredis** — Redis-заглушка для тестов
- **Docker / Docker Compose** — развёртывание

## Структура проекта

~~~text
content-api/
├── app/
│   ├── main.py              # точка входа FastAPI, роутеры, CORS, /health, /metrics, lifespan (admin + pubsub)
│   ├── config.py            # настройки через pydantic-settings (.env)
│   ├── database.py          # async engine, сессия, get_db
│   ├── dependencies.py      # зависимости FastAPI (get_current_user, get_current_user_optional, get_current_superuser)
│   ├── security.py          # JWT, хеширование паролей, токены
│   ├── startup.py           # создание админа при старте
│   ├── cache.py             # Redis-кэш (get/set/delete/delete_pattern)
│   ├── ws.py                # ConnectionManager, build_event, WS-эндпоинты
│   ├── events.py            # publish_event, pubsub listener (Redis Pub/Sub)
│   ├── utils/
│   │   └── slug.py          # утилита генерации slug
│   ├── models/              # SQLAlchemy модели
│   │   ├── base.py
│   │   ├── article.py
│   │   ├── category.py
│   │   ├── tag.py
│   │   ├── user.py
│   │   ├── comment.py       # вложенные (parent_id, root_id, depth)
│   │   └── like.py          # полиморфные лайки (article_id / comment_id)
│   ├── schemas/             # Pydantic схемы (v2, from_attributes)
│   │   ├── article.py
│   │   ├── category.py
│   │   ├── tag.py
│   │   ├── user.py
│   │   ├── comment.py       # CommentResponse с replies
│   │   ├── like.py          # LikeResponse
│   │   ├── auth.py          # схемы аутентификации
│   │   └── pagination.py    # пагинация (limit/offset)
│   └── routers/             # API роутеры
│       ├── articles.py      # + лайки статей, дерево комментариев статьи
│       ├── auth.py
│       ├── categories.py
│       ├── tags.py
│       ├── users.py
│       └── comments.py      # + лайки комментариев, reply
├── alembic/                 # миграции
├── Dockerfile               # multi-stage образ (python:3.12-slim), non-root пользователь appuser
├── entrypoint.sh            # alembic upgrade head перед стартом uvicorn
├── docker-compose.yml       # сервисы app + db + redis (локально)
├── docker-compose.deploy.yml# сервисы app + db + redis (деплой, image: wk00ff/content-api:latest)
├── .env.example             # пример переменных окружения
├── requirements.txt         # зависимости
└── README.md
~~~
## API

Все REST-эндпоинты под префиксом `/api/v1`. WebSocket-эндпоинты — без префикса (`/ws/...`).

### Аутентификация — `/api/v1/auth`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/register` | Регистрация пользователя | `UserCreate` (`email`, `name`, `password`) |
| POST | `/login` | Вход, получение access + refresh токенов | form-data (`username=email`, `password`) |
| POST | `/refresh` | Обновление access токена по refresh | `RefreshRequest` (`refresh_token`) |

`UserCreate`: `email`, `name`, `password` (min 8)
`Token`: `access_token`, `refresh_token`, `token_type="bearer"`

### Пользователи — `/api/v1/users`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| GET | `/me` | Профиль текущего пользователя | — |
| PUT | `/me` | Обновление name/email текущего пользователя | `UserUpdate` |
| POST | `/me/password` | Смена пароля текущего пользователя | `ChangePasswordRequest` |
| GET | `/` | Список пользователей (только админ) | — |
| GET | `/{user_id}` | Пользователь по ID (только админ) | — |
| DELETE | `/{user_id}` | Удалить пользователя (только админ) | — |

`UserUpdate`: `name?`, `email?`
`ChangePasswordRequest`: `old_password`, `new_password` (min 8)

### Роли и права

- **is_active** — пользователь активен и может входить в систему. Неактивные пользователи заблокированы.
- **is_superuser** — администратор. Может управлять любыми пользователями, видеть все статьи и комментарии, создавать/редактировать/удалять категории и теги.
- Обычный пользователь может редактировать только свой профиль и пароль, видеть и редактировать только свои статьи и комментарии.
- Справочники (категории, теги) — только админ.

### Статьи — `/api/v1/articles`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать статью | `ArticleCreate` |
| GET | `/` | Список статей (пагинация, фильтрация, сортировка) | — |
| GET | `/{article_id}` | Статья по ID | — |
| PUT | `/{article_id}` | Обновить статью | `ArticleCreate` |
| DELETE | `/{article_id}` | Удалить статью | — |
| GET | `/{article_id}/comments` | Дерево комментариев статьи | — |
| POST | `/{article_id}/like` | Лайкнуть статью (идемпотентно) | — |
| DELETE | `/{article_id}/like` | Снять лайк со статьи (идемпотентно) | — |

`ArticleCreate`: `title`, `content?`, `category_id?`, `tag_ids?`
`ArticleResponse`: `id`, `title`, `slug`, `content?`, `category?`, `user?`, `tags`, `comments`, `likes_count`, `is_liked`, `created_at`, `updated_at`
`LikeResponse`: `likes_count`, `is_liked`

- `slug` генерируется автоматически из `title` через `python-slugify`.
- Пагинация: `limit` (по умолчанию 20, максимум 100), `offset` (по умолчанию 0).
- Фильтрация: `category_id`, `user_id`, `tag_id`, `search` (по title/content), `sort_by` (`created_at` / `updated_at` / `title`), `order` (`asc` / `desc`).
- `is_liked` вычисляется для текущего пользователя (аноним — `false`); в кэше хранится `false`, пересчитывается в роутере.
- Кэширование через Redis (список статей и отдельные статьи); инвалидация при мутациях и лайках.

### Категории — `/api/v1/categories`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать категорию (только админ) | `CategoryCreate` |
| GET | `/` | Список категорий | — |
| GET | `/{category_id}` | Категория по ID | — |
| PUT | `/{category_id}` | Обновить категорию (только админ) | `CategoryCreate` |
| DELETE | `/{category_id}` | Удалить категорию (только админ) | — |

`CategoryCreate`: `name` (slug генерируется автоматически)
`CategoryResponse`: `id`, `name`, `slug`, `created_at`

### Теги — `/api/v1/tags`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать тег (только админ) | `TagCreate` |
| GET | `/` | Список тегов | — |
| GET | `/{tag_id}` | Тег по ID | — |
| PUT | `/{tag_id}` | Обновить тег (только админ) | `TagCreate` |
| DELETE | `/{tag_id}` | Удалить тег (только админ) | — |

`TagCreate`: `name` (slug генерируется автоматически)
`TagResponse`: `id`, `name`, `slug`, `created_at`

### Комментарии — `/api/v1/comments`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать корневой комментарий | `CommentCreate` |
| GET | `/` | Список комментариев (пагинация, фильтр `article_id`) | — |
| GET | `/{comment_id}` | Комментарий по ID | — |
| PUT | `/{comment_id}` | Обновить комментарий | `CommentCreate` |
| DELETE | `/{comment_id}` | Удалить комментарий (каскадно с детьми) | — |
| POST | `/{comment_id}/reply` | Ответить на комментарий | `ReplyCreate` (`text`) |
| POST | `/{comment_id}/like` | Лайкнуть комментарий (идемпотентно) | — |
| DELETE | `/{comment_id}/like` | Снять лайк с комментария (идемпотентно) | — |

`CommentCreate`: `text`, `article_id`
`ReplyCreate`: `text`
`CommentResponse`: `id`, `text`, `article_id`, `user_id?`, `user?`, `parent_id?`, `root_id?`, `depth`, `likes_count`, `is_liked`, `replies`, `created_at`, `updated_at`

- Вложенность: `parent_id` (на кого отвечают), `root_id` (ID корневого комментария; у корня `root_id = id`), `depth` (0 для корня).
- `max_depth = 5`. При ответе на комментарий с `depth = 5` новый комментарий получает `depth = 5` (схлопывание, не 400), `parent_id` = тот, на кого ответили.
- `replies` заполняется в `GET /articles/{article_id}/comments` (дерево); в плоских ответах — `[]`.
- Редактировать/удалять может только автор или админ. Удаление родителя каскадно удаляет детей (FK `ondelete="CASCADE"` + ORM cascade).
- `updated_at` обновляется при редактировании.

### WebSocket — `/ws/...`

| Путь | Канал | Доступ | Описание |
|------|-------|--------|----------|
| `/ws/article/{article_id}` | `article:{article_id}` | аноним (read-only) / авторизованный | Комментарии и лайки статьи |
| `/ws/articles` | `articles` | аноним / авторизованный | Статьи (created/updated/deleted) и лайки статей |
| `/ws/categories` | `categories` | аноним / авторизованный | Категории (created/updated/deleted) |
| `/ws/tags` | `tags` | аноним / авторизованный | Теги (created/updated/deleted) |
| `/ws/users` | `users` | только superuser | Пользователи (created/updated/deleted) |

- Для `/ws/users` JWT передаётся только для получения одноразового тикета: сначала `POST /api/v1/auth/ws-ticket` с `Authorization: Bearer <access_token>` (только `is_superuser`), затем подключение `/ws/users?ticket=<ticket>`. Ответ: `{"ticket": "<ticket>", "expires_in": 30}`.
- Тикет одноразовый (сохраняется в Redis с TTL 30 секунд; при повторном использовании соединение закрывается кодом `1008`). JWT в query параметре `/ws/users` не принимается.
- Для публичных каналов (`/ws/article/{article_id}`, `/ws/articles`, `/ws/categories`, `/ws/tags`) JWT в query `?token=` не требуется.
- Клиент ничего не шлёт (read-only); сервер пушит события. Соединение держится до disconnect.
- Формат сообщения:

~~~json
{
  "type": "like_added",
  "data": { "...": "..." },
  "event_id": "uuid4",
  "ts": "2026-12-25T12:00:00+00:00"
}
~~~

### События

| Тип | Канал(ы) | Payload (data) |
|-----|----------|----------------|
| `article_created` | `articles` | лайт статьи: `id, title, slug, content, category_id, user_id, created_at, updated_at, likes_count: 0, is_liked: false` |
| `article_updated` | `articles`, `article:{id}` | тот же лайт |
| `article_deleted` | `articles`, `article:{id}` | `{id}` |
| `comment_created` | `article:{article_id}` | лайт комментария: `id, text, article_id, user_id, parent_id, root_id, depth, likes_count: 0, is_liked: false, created_at, updated_at` |
| `comment_updated` | `article:{article_id}` | тот же лайт |
| `comment_deleted` | `article:{article_id}` | `{id}` |
| `like_added` | `articles` + `article:{id}` (статья); `article:{id}` (коммент) | `{target_type: "article"\|"comment", target_id, likes_count, user_id}` (+ `article_id` для коммента) |
| `like_removed` | то же | то же |
| `category_created` / `category_updated` | `categories` | `{id, name, slug, created_at}` |
| `category_deleted` | `categories` | `{id}` |
| `tag_created` / `tag_updated` | `tags` | `{id, name, slug, created_at}` |
| `tag_deleted` | `tags` | `{id}` |
| `user_created` | `users` | `{id, email, name, is_active, is_superuser, created_at}` |
| `user_updated` | `users` | то же |
| `user_deleted` | `users` | `{id}` |

- Публикация: `publish_event(channel, event_type, data)` → Redis Pub/Sub канал `ws:{channel}`.
- Listener: `psubscribe("ws:*")` → `manager.broadcast(channel_key, event)`.
- Если Redis недоступен — публикация логируется и не ломает запрос; listener не стартует.

### Публичные эндпоинты (без auth)

| Путь | Описание |
|------|----------|
| `/` | Статус приложения |
| `/health` | Проверка здоровья (подключение к БД) |
| `/metrics` | Prometheus метрики |
| `/docs` | Swagger UI |
| `/openapi.json` | OpenAPI схема |

## Переменные окружения (`.env`)

| Переменная | По умолчанию | Описание |
|------------|--------------|----------|
| `APP_NAME` | `content-api` | Название приложения |
| `ENVIRONMENT` | `local` | `local` / `development` / `production` |
| `DEBUG` | `false` | Режим отладки |
| `DATABASE_URL` | — | Строка подключения к PostgreSQL (asyncpg) |
| `API_V1_PREFIX` | `/api/v1` | Префикс для всех REST-роутов |
| `SECRET_KEY` | `change-me-in-production` | Секретный ключ для JWT (обязательно сменить в production) |
| `ALGORITHM` | `HS256` | Алгоритм подписи JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Время жизни access токена (минуты) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Время жизни refresh токена (дни) |
| `ADMIN_EMAIL` | `None` | Email администратора (создаётся при старте) |
| `ADMIN_PASSWORD` | `None` | Пароль администратора (создаётся при старте) |
| `CORS_ORIGINS` | `*` | Разрешённые origins для CORS |
| `REDIS_URL` | `redis://localhost:6379/0` | URL Redis для кэша и Pub/Sub |

Пример `.env`:

~~~dotenv
APP_NAME=content-api
ENVIRONMENT=local
DEBUG=true
DATABASE_URL=postgresql+asyncpg://admin:secret@db:5432/content_db
API_V1_PREFIX=/api/v1
SECRET_KEY=change-me-in-production
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7
ADMIN_EMAIL=admin@example.com
ADMIN_PASSWORD=change-me-admin-password
CORS_ORIGINS=*
REDIS_URL=redis://redis:6379/0
~~~

## Запуск

### Локально (без Docker)

~~~bash
# создать и активировать venv
python -m venv .venv
.venv\Scripts\activate

# установить зависимости
pip install -r requirements.txt

# скопировать пример окружения
copy .env.example .env
# отредактировать .env под свои данные

# поднять db и redis
docker compose up db redis -d

# применить миграции
alembic upgrade head

# запустить
uvicorn app.main:app --reload
~~~

При старте приложения администратор создаётся автоматически из переменных `ADMIN_EMAIL` и `ADMIN_PASSWORD`, если они заданы.

Документация: `http://localhost:8000/docs`

### Через Docker Compose

~~~bash
# скопировать пример окружения
copy .env.example .env

# собрать и запустить
docker compose up --build

# остановить и удалить тома
docker compose down -v
~~~

Приложение будет доступно на `http://localhost:8000/api/v1/`, документация на `http://localhost:8000/docs`.

В контейнере `entrypoint.sh` автоматически прогоняет `alembic upgrade head` перед стартом uvicorn, поэтому таблицы создадутся сами.

## Миграции

~~~bash
# создать новую миграцию
alembic revision --autogenerate -m "описание изменений"

# применить все миграции
alembic upgrade head
~~~

Текущая цепочка миграций (head — `a1b2c3d4e5f6`):

~~~text
2fc9bffdb785 (initial: articles)
  → 8f1b9b91eb70 (category, tag, author, comment)
    → 88ef120e2f5f (merge author into user)
      → 572613ffbe71 (user.name NOT NULL)
        → 9c1d2e3f4a5b (likes)
          → a1b2c3d4e5f6 (comment nesting: parent_id, root_id, depth, updated_at)
~~~
## Тесты

- **pytest** — фреймворк тестирования
- **fakeredis** — Redis-заглушка для тестов
- **coverage ~92%** — покрытие кода тестами
- **ruff** — линтер и форматтер
- **mypy** — статическая проверка типов
- **123 теста** — REST, лайки, дерево комментариев, WS (менеджер, эндпоинты, интеграция с Pub/Sub), события

Запуск тестов:

~~~bash
pytest
pytest --cov=app --cov-report=term-missing
~~~

## Автор

william — 2026.