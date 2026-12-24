![CI](https://github.com/wk00FF/content-api/actions/workflows/ci.yml/badge.svg)

# Content API

REST API на FastAPI для управления контентом: статьи, категории, теги, пользователи и комментарии.  
Работает на PostgreSQL, миграции через Alembic, разворачивается через Docker Compose.

## Что это вообще

Это бэкенд для контент-платформы. Есть статьи с привязкой к категории, автору и тегам, комментарии к статьям, аутентификация по JWT, роли пользователей и полноценный CRUD для каждого справочника. Всё асинхронное, типизированное, с валидацией Pydantic v2.

## Стек

- **FastAPI** — веб-фреймворк
- **SQLAlchemy 2.0** (async) — ORM
- **PostgreSQL 15** — база данных
- **Pydantic v2** — валидация и сериализация
- **Alembic** — миграции БД
- **JWT (pyjwt)** — аутентификация
- **passlib[bcrypt]** — хеширование паролей
- **python-slugify** — генерация slug
- **python-multipart** — загрузка файлов / формы
- **Docker / Docker Compose** — развёртывание

## Структура проекта

```
content-api/
├── app/
│   ├── main.py              # точка входа FastAPI, подключение роутеров, CORS
│   ├── config.py            # настройки через pydantic-settings (.env)
│   ├── database.py          # async engine, сессия, get_db
│   ├── dependencies.py      # зависимости FastAPI (get_current_user и т.д.)
│   ├── security.py          # JWT, хеширование паролей, токены
│   ├── startup.py           # создание админа при старте
│   ├── utils/
│   │   └── slug.py          # утилита генерации slug
│   ├── models/              # SQLAlchemy модели
│   │   ├── base.py
│   │   ├── article.py
│   │   ├── category.py
│   │   ├── tag.py
│   │   ├── user.py
│   │   └── comment.py
│   ├── schemas/             # Pydantic схемы (v2, from_attributes)
│   │   ├── article.py
│   │   ├── category.py
│   │   ├── tag.py
│   │   ├── user.py
│   │   ├── comment.py
│   │   ├── auth.py          # схемы аутентификации
│   │   └── pagination.py    # пагинация
│   └── routers/             # API роутеры
│       ├── articles.py
│       ├── auth.py
│       ├── categories.py
│       ├── tags.py
│       ├── users.py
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

### Аутентификация — `/api/v1/auth`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/register` | Регистрация пользователя | `AuthRegister` |
| POST | `/login` | Вход, получение access + refresh токенов | `AuthLogin` |
| POST | `/refresh` | Обновление access токена по refresh | `AuthRefresh` |

`AuthRegister`: `email`, `name`, `password`  
`AuthLogin`: `email`, `password`  
`AuthRefresh`: `refresh_token`

### Пользователи — `/api/v1/users`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| GET | `/me` | Профиль текущего пользователя | — |
| PUT | `/me/password` | Смена пароля текущего пользователя | `PasswordChange` |
| GET | `/` | Список пользователей (только админ) | — |
| GET | `/{user_id}` | Пользователь по ID (только админ) | — |
| PUT | `/{user_id}` | Обновить пользователя (только админ) | `UserUpdate` |
| DELETE | `/{user_id}` | Удалить пользователя (только админ) | — |

`PasswordChange`: `current_password`, `new_password`  
`UserUpdate`: `email?`, `name?`, `is_active?`, `is_superuser?`

### Роли и права

- **is_active** — пользователь активен и может входить в систему. Неактивные пользователи заблокированы.
- **is_superuser** — администратор. Может управлять любыми пользователями, видеть все статьи и комментарии.
- Обычный пользователь может редактировать только свой профиль и пароль, видеть свои статьи и комментарии.

### Статьи — `/api/v1/articles`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать статью | `ArticleCreate` |
| GET | `/` | Список статей (пагинация, фильтрация, сортировка) | — |
| GET | `/{article_id}` | Статья по ID | — |
| PUT | `/{article_id}` | Обновить статью | `ArticleUpdate` |
| DELETE | `/{article_id}` | Удалить статью | — |

`ArticleCreate`: `title`, `slug?`, `content?`, `category_id?`, `tag_ids?`  
`ArticleUpdate`: `title?`, `slug?`, `content?`, `category_id?`, `tag_ids?`  
`ArticleResponse`: `id`, `title`, `slug`, `content?`, `category?`, `user`, `tags`, `comments`, `created_at`, `updated_at`

- `slug` генерируется автоматически из `title` через `python-slugify`, если не передан явно.
- Поддерживается пагинация (`page`, `page_size`), фильтрация по `category_id`, сортировка по `created_at`, `updated_at`, `title`.
- Вместо `author` используется `user` (связь с таблицей `users`).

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

### Комментарии — `/api/v1/comments`

| Метод | Путь | Описание | Тело |
|-------|------|----------|------|
| POST | `/` | Создать комментарий | `CommentCreate` |
| GET | `/` | Список комментариев (пагинация, фильтр `article_id`) | — |
| GET | `/{comment_id}` | Комментарий по ID | — |
| PUT | `/{comment_id}` | Обновить комментарий | `CommentUpdate` |
| DELETE | `/{comment_id}` | Удалить комментарий | — |

`CommentCreate`: `text`, `article_id`  
`CommentUpdate`: `text?`  
`CommentResponse`: `id`, `text`, `article_id`, `user_id`, `user`, `created_at`

- `user_id` — автор комментария (связь с `users`).
- Поддерживается пагинация и фильтрация по `article_id`.

## Переменные окружения (`.env`)

| Переменная | По умолчанию | Описание |
|------------|--------------|----------|
| `APP_NAME` | `content-api` | Название приложения |
| `ENVIRONMENT` | `local` | `local` / `development` / `production` |
| `DEBUG` | `false` | Режим отладки |
| `DATABASE_URL` | — | Строка подключения к PostgreSQL (asyncpg) |
| `API_V1_PREFIX` | `/api/v1` | Префикс для всех API-роутов |
| `SECRET_KEY` | `change-me-in-production` | Секретный ключ для JWT (обязательно сменить в production) |
| `ALGORITHM` | `HS256` | Алгоритм подписи JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Время жизни access токена (минуты) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Время жизни refresh токена (дни) |
| `ADMIN_EMAIL` | `None` | Email администратора (создаётся при старте) |
| `ADMIN_PASSWORD` | `None` | Пароль администратора (создаётся при старте) |
| `CORS_ORIGINS` | `*` | Разрешённые origins для CORS |

Пример `.env`:
```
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

При старте приложения администратор создаётся автоматически из переменных `ADMIN_EMAIL` и `ADMIN_PASSWORD`, если они заданы.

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

## Тесты

- **pytest** — фреймворк тестирования
- **coverage ~93%** — покрытие кода тестами
- **ruff** — линтер и форматтер
- **mypy** — статическая проверка типов

Запуск тестов:
```bash
pytest
pytest --cov=app --cov-report=term-missing
```

## Автор

william — 2026.