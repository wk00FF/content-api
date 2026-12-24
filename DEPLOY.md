# 🚀 Деплой Content API через Docker

> Образ `wk00ff/content-api:latest` лежит на Docker Hub.
> Документ описывает базовый деплой. Актуальная версия API и переменные окружения — в README.
> Для продакшна добавь Redis (сервис redis в docker-compose.deploy.yml) и задай SECRET_KEY, ADMIN_EMAIL, ADMIN_PASSWORD, REDIS_URL.

---

## ⚠️ Главное: образ ≠ весь стек

Ты запушил **только приложение**. Postgres в образе нет.
На целевой машине нужно поднять **оба сервиса** (app + db) и связать их через docker-compose.

| Артефакт | Где живёт | Зачем |
|---|---|---|
| Твой код (Python) | Git (GitHub/GitLab) | Исходники для сборки |
| Твой образ | Docker Hub (`wk00ff/content-api`) | Готовая коробка для запуска |
| База | Отдельный контейнер + volume | Данные |

---

## 📄 Файл `docker-compose.deploy.yml`

Кладётся рядом с `.env` на целевой машине. Отличается от локального тем, что вместо `build: .` используется `image:`.

```yaml
services:
  db:
    image: postgres:15-alpine
    container_name: content_api_db
    environment:
      POSTGRES_USER: admin
      POSTGRES_PASSWORD: secret
      POSTGRES_DB: content_db
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U admin -d content_db"]
      interval: 5s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7-alpine
    container_name: content_api_redis
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 5s
      retries: 5

  app:
    image: wk00ff/content-api:latest
    container_name: content_api_app
    ports:
      - "8000:8000"
    environment:
      DATABASE_URL: postgresql+asyncpg://admin:secret@db:5432/content_db
      APP_NAME: Content API
      DEBUG: "false"
      API_V1_PREFIX: /api/v1
      SECRET_KEY: ${SECRET_KEY}
      ADMIN_EMAIL: ${ADMIN_EMAIL}
      ADMIN_PASSWORD: ${ADMIN_PASSWORD}
      REDIS_URL: redis://redis:6379/0
    depends_on:
      db:
        condition: service_healthy
      redis:
        condition: service_healthy
    restart: unless-stopped

volumes:
  pgdata:
```

### 🔑 Критично про `DATABASE_URL`

Хост = **`db`**, а НЕ `localhost`.
Внутри docker-сети сервисы видят друг друга по именам сервисов из compose-файла.
Если поставить `localhost` — приложение будет искать базу внутри своего же контейнера и упадёт.

---

## 📄 Файл `.env` (опционально, для выноса секретов)

```dotenv
POSTGRES_USER=admin
POSTGRES_PASSWORD=secret
POSTGRES_DB=content_db
DATABASE_URL=postgresql+asyncpg://admin:secret@db:5432/content_db
APP_NAME=Content API
DEBUG=false
API_V1_PREFIX=/api/v1
SECRET_KEY=change-me-in-production
ADMIN_EMAIL=admin@example.com
ADMIN_PASSWORD=change-me-admin-password
REDIS_URL=redis://redis:6379/0
```

Если используешь `.env` — в compose подставляй через `${SECRET_KEY}` и т.д. Для учебного проекта можно захардкодить прямо в yaml, проще.

---

## 🛠 Развёртывание на другой машине (пошагово)

### Требования к целевой машине
- Установленный **Docker Engine** + **docker compose v2**.
- Python, Node, git — **не нужны**.
- Открытый порт `8000` (или другой, если переназначил).

### Шаг 1. Скопировать файлы на машину

Через scp (если VPS):
```bash
scp docker-compose.deploy.yml user@IP:/home/user/content-api/
scp .env user@IP:/home/user/content-api/
```

Или руками через флешку/RDP/whatever.

### Шаг 2. Запустить стек

```bash
ssh user@IP
cd /home/user/content-api
docker compose -f docker-compose.deploy.yml up -d
```

Docker сам:
- скачает `wk00ff/content-api:latest` с Hub'а,
- скачает `postgres:15-alpine`,
- скачает `redis:7-alpine`,
- создаст сеть и volume `pgdata`,
- запустит контейнеры.

### Шаг 3. Проверить миграции

```bash
docker compose -f docker-compose.deploy.yml logs app
```

В логах должно быть:
1. Сначала строчки от `alembic upgrade head` (это `entrypoint.sh` отработал).
2. Потом `Uvicorn running on http://0.0.0.0:8000`.

### Шаг 4. Проверить API

```bash
curl http://localhost:8000/api/v1/articles/
```

Ответ: `[]` со статусом 200.

В браузере: `http://IP_МАШИНЫ:8000/api/v1/docs` — Swagger.

---

## 🔄 Обновление образа в будущем

### На машине разработки (Windows)

После изменения кода:
```powershell
docker build -t wk00ff/content-api:latest .
docker push wk00ff/content-api:latest
```

### На целевой машине

```bash
docker compose -f docker-compose.deploy.yml pull app
docker compose -f docker-compose.deploy.yml up -d
```

`pull` скачает свежий образ, `up -d` пересоздаст контейнер app.
**База и её данные не тронутся** — volume `pgdata` живёт отдельно от образов.

---

## ⚠️ Подводные камни

### 1. Пароль `secret` в открытом виде
Для локальной разработки — норм. Для прода на публичном сервере — **нет**.
Варианты: env-файлы с правами `600`, docker secrets, managed БД от провайдера.

### 2. Тег `latest` — это ловушка
Когда пушишь новый образ с тем же тегом, `pull` его скачает. Но если образ уже был закеширован — может не обновиться.
Для прода лучше теги по версиям: `wk00ff/content-api:0.1.0`, `0.1.1`.
Для учебного проекта `latest` ок.

### 3. `entrypoint.sh` прогоняет миграции при каждом старте
Для одного контейнера — правильно.
Для кластера из 10 реплик — они одновременно полезут делать `alembic upgrade head` и подерутся.
Тогда миграции выносят в отдельный job / init-контейнер.

### 4. Firewall на VPS
Если это облачный сервер (Timeweb, Selectel, DigitalOcean) — порт 8000 по умолчанию закрыт.
Либо открой в security group, либо ставь **nginx/Caddy** перед приложением и прокси на 80/443.

### 5. `restart: unless-stopped`
Уже стоит в compose. После ребута машины контейнеры поднимутся сами.
Это важно для прода.

---

## 🛣 Куда дальше

### Вариант А — второй домашний комп / ноутбук
Скопировать два файла, `docker compose up -d`. Тренировка без затрат.

### Вариант Б — дешёвый VPS
Timeweb / Selectel / Reg.ru от 200–400 руб/мес.
Ставишь Docker, копируешь файлы, `up -d`. Получаешь публичный URL.
Это "настоящий" деплой, всё сам.

### Вариант В — Render / Railway / Fly.io
Managed PaaS. Пушишь код в GitHub, сервис сам собирает, сам поднимает базу, сам даёт URL.
Меньше администрирования, но это обёртка, не голый Docker.

---

## 📌 Чек-лист перед деплоем

- [ ] `docker login` выполнен
- [ ] `docker tag` под свой username
- [ ] `docker push` завершился без ошибок
- [ ] На `hub.docker.com/r/wk00ff/content-api` виден тег `latest`
- [ ] `docker-compose.deploy.yml` создан и отличается от локального (`image:` вместо `build:`)
- [ ] `DATABASE_URL` указывает на хост `db`, не `localhost`
- [ ] На целевой машине стоит Docker Engine + compose v2
- [ ] Порт 8000 открыт в firewall (если продакшн-сервер)
- [ ] Заданы `SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `REDIS_URL`
- [ ] Сервис `redis` добавлен в `docker-compose.deploy.yml`
