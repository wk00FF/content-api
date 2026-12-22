# Content API

REST API на FastAPI для управления контентом: статьи, категории, теги, авторы и комментарии.  
Работает на PostgreSQL, миграции через Alembic, разворачивается через Docker Compose.

## Что это вообще

Это бэкенд для контент-платформы. Есть статьи с привязкой к категории, автору и тегам, комментарии к статьям, и полноценный CRUD для каждого справочника. Всё асинхронное, типизированное, с валидацией Pydantic v2.

## Стек

- **FastAPI** — веб-фреймворк
- **SQLAlchemy 2.0** (async) — ORM
- **PostgreSQL 15** — база данных
- **Pydantic v2** — валидация и сериализация
- **Alembic** — миграции БД
- **Docker / Docker Compose** — развёртывание

## Структура проекта

```
content-api/
├── app/
│   ├── main.py              # точка входа FastAPI, подключение роутеров
│   ├── config.py            # настройки через pydantic-settings (.env)
│   ├── database.py          # async engine, сессия, get_db
│   ├── models/              # SQLAlchemy модели
│   │   ├── base.py
│   │   ├── article.py
│   │   ├── category.py
│   │   ├── tag.py
│   │   ├── author.py
│   │   └── comment.py
│   ├── schemas/             # Pydantic схемы (v2, from_attributes)
│   │   ├── article.py
│   │   ├── category.py
│   │   ├── tag.py
│   │   ├── author.py
│   │   └── comment.py
│   └── routers/             # API роутеры
│       ├── articles.py
│       ├── categories.py
│       ├── tags.py
│       ├── authors.py
│       └── comments.py
├── alembic/                 # миграции
├── Dockerfile               # образ приложения (python:3.15-slim)
├── entrypoint.sh            # alembic upgrade head перед стартом uvicorn
├── docker-compose.yml       # сервисы app + db
├── .env.example             # пример переменных окружения
├── requirements.txt         # зависимости
└── README.md
```

## API

Все эндпоинты под префиксом `/api/v1`.

### Статьи — `/api/v1/articles`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать статью | `ArticleCreate` |
| GET | `/` | Список статей (с категорией, автором, тегами, комментариями) | — |
| GET | `/{article_id}` | Статья по ID | — |
| PUT | `/{article_id}` | Обновить статью | `ArticleCreate` |
| DELETE | `/{article_id}` | Удалить статью | — |

`ArticleCreate`: `title`, `slug`, `content?`, `category_id?`, `author_id?`, `tag_ids?`  
`ArticleResponse`: `id`, `title`, `slug`, `content?`, `category?`, `author?`, `tags`, `comments`, `created_at`, `updated_at`

### Категории — `/api/v1/categories`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать категорию | `CategoryCreate` |
| GET | `/` | Список категорий | — |
| GET | `/{category_id}` | Категория по ID | — |
| PUT | `/{category_id}` | Обновить категорию | `CategoryCreate` |
| DELETE | `/{category_id}` | Удалить категорию | — |

`CategoryCreate`: `name`, `slug`  
`CategoryResponse`: `id`, `name`, `slug`, `created_at`

### Теги — `/api/v1/tags`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать тег | `TagCreate` |
| GET | `/` | Список тегов | — |
| GET | `/{tag_id}` | Тег по ID | — |
| PUT | `/{tag_id}` | Обновить тег | `TagCreate` |
| DELETE | `/{tag_id}` | Удалить тег | — |

`TagCreate`: `name`, `slug`  
`TagResponse`: `id`, `name`, `slug`, `created_at`

### Авторы — `/api/v1/authors`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать автора | `AuthorCreate` |
| GET | `/` | Список авторов | — |
| GET | `/{author_id}` | Автор по ID | — |
| PUT | `/{author_id}` | Обновить автора | `AuthorCreate` |
| DELETE | `/{author_id}` | Удалить автора | — |

`AuthorCreate`: `name`, `email`  
`AuthorResponse`: `id`, `name`, `email`, `created_at`

### Комментарии — `/api/v1/comments`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать комментарий | `CommentCreate` |
| GET | `/` | Список комментариев | — |
| GET | `/{comment_id}` | Комментарий по ID | — |
| PUT | `/{comment_id}` | Обновить комментарий | `CommentCreate` |
| DELETE | `/{comment_id}` | Удалить комментарий | — |

`CommentCreate`: `text`, `article_id`  
`CommentResponse`: `id`, `text`, `article_id`, `created_at`

## Переменные окружения (`.env`)

| Переменная | По умолчанию | Описание |
|------------|--------------|----------|
| `APP_NAME` | `content-api` | Название приложения |
| `ENVIRONMENT` | `local` | `local` / `development` / `production` |
| `DEBUG` | `false` | Режим отладки |
| `DATABASE_URL` | — | Строка подключения к PostgreSQL (asyncpg) |
| `API_V1_PREFIX` | `/api/v1` | Префикс для всех API-роутов |

Пример `.env`:
```
APP_NAME=content-api
ENVIRONMENT=local
DEBUG=true
DATABASE_URL=postgresql+asyncpg://admin:secret@db:5432/content_db
API_V1_PREFIX=/api/v1
```

## Запуск

### Локально (без Docker)

```bash
# создать и активировать venv
python -m venv .venv
.venv\Scripts\activate

# установить зависимости
pip install -r requirements.txt

# скопировать пример окружения
copy .env.example .env
# отредактировать .env под свои данные

# применить миграции
alembic upgrade head

# запустить
uvicorn app.main:app --reload
```

Документация: `http://localhost:8000/docs`

### Через Docker Compose

```bash
# скопировать пример окружения
copy .env.example .env

# собрать и запустить
docker compose up --build

# остановить и удалить тома
docker compose down -v
```

Приложение будет доступно на `http://localhost:8000/api/v1/`, документация на `http://localhost:8000/docs`.

В контейнере `entrypoint.sh` автоматически прогоняет `alembic upgrade head` перед стартом uvicorn, поэтому таблицы создадутся сами.

## Миграции

```bash
# создать новую миграцию
alembic revision --autogenerate -m "описание изменений"

# применить все миграции
alembic upgrade head
```

## Автор

william — 2026.