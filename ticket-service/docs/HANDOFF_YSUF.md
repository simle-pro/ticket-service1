# Для Ysuf: как подключить booking-service к payment-service

Привет! payment-service (оплата, webhook, возвраты, сверка) готов и покрыт тестами. Ниже всё, что нужно
с твоей стороны, чтобы связка заработала.

> **Пока делаем ТОЛЬКО БЭКЕНД. Фронтенд (frontend/) НЕ трогать, займёмся им вместе после того, как бэкенд пройдёт автопроверку.**

## 1. Как скачать мои изменения
```bash
git fetch origin
git checkout main && git pull
# если PR ещё не смёржен — посмотреть мой код:
git checkout yahyo/payment-service
# свою работу начинай от main:
git checkout main
git checkout -b ysuf/booking-service
```

## 2. Что тебе сделать (раздел 5 ТЗ)
- **booking-service**: места, брони (`POST /bookings` с `SELECT … FOR UPDATE`, частичный уникальный индекс
  одной активной брони на место), истечение брони (ленивое + фоновое, `HOLD_SECONDS`, по умолчанию 300 с = 5 минут),
  срок билета 3 часа, `GET /seats`, `GET /bookings/{id}`, `POST /test/reset` (с вызовом моего `/internal/reset`).
- **docker-compose.yml**: `db` (postgres:16, volume, healthcheck), `booking-service`, `payment-service`, `proxy`;
  сервисы стартуют после `db: condition: service_healthy`; везде `restart: unless-stopped`.
- **proxy/** (HTTPS для `student7.softclub.tj` и `student8.softclub.tj`):
  - `POST /bookings/{id}/pay` → `payment-service:8000`
  - `POST /webhooks/payment` → `payment-service:8000`
  - всё остальное (`/seats`, `/bookings`, `/bookings/{id}`, `/test/reset`) → `booking-service:8000`
  - `/internal/*` — **закрыт** (404/403), наружу не пропускать.
  - Важно: правило для `/bookings/{id}/pay` должно стоять **раньше**, чем общее `/bookings`.
- **db/init.sql**: создать базы `booking_db` и `payment_db`. Таблицы payment_db мой сервис создаёт сам (Alembic при старте).

## 3. Внутренние эндпоинты, которые ты должен реализовать (контракт 4.3, без изменений)
**Каждый** запрос от меня приходит с заголовком `X-Team-Token: <TEAM_TOKEN>`. Нет/неверный → **401**.

### `GET /internal/bookings/{id}`
- 200 `{"id": "uuid", "seat_id": 15, "status": "held", "expires_at": "2027-01-11T09:05:00Z"}`
- статус **с учётом истечения**: просроченная `held` отдаётся как `expired`.
- нет брони или id не UUID → **404** (не 422).

### `POST /internal/bookings/{id}/confirm`  тело `{"payment_id": "<uuid строкой>"}`
Атомарно, одна транзакция, `SELECT … FOR UPDATE` по брони:
| Ситуация | Действие | Ответ |
|---|---|---|
| `held` и `expires_at > now()` (время БД) | бронь → `paid`, `paid_payment_id` = payment_id, место → `sold` | 200 `{"result": "paid"}` |
| уже `paid` **этим же** payment_id | ничего | 200 `{"result": "paid"}` |
| уже `paid` **другим** платежом | ничего | 200 `{"result": "refund_required"}` |
| истекла / `expired` / `refunded` | бронь → `expired` (если ещё не); место → `free`, **только если его не держит/не купила другая бронь** | 200 `{"result": "refund_required"}` |
| брони нет | — | 404 |

Ответ строго `{"result": "paid"}` или `{"result": "refund_required"}` — другое тело я считаю ошибкой и повторю позже.
`payment_id` — это UUID моего платежа; сравнивай как строку. Я могу прислать `confirm` повторно с тем же `payment_id` (сверка) — должно быть идемпотентно.

### `POST /internal/bookings/{id}/mark-refunded`  тело `{"payment_id": "<uuid>"}`
- бронь **не** `paid` → `refunded`; бронь `paid` → статус не меняется (возвращали лишний платёж).
- 200 (тело любое) / 404, если брони нет. Может прийти повторно.

### Мой эндпоинт, который вызываешь ты
`POST http://payment-service:8000/internal/reset` с `X-Team-Token` → 200 `{"status": "ok"}` (очищает payment_db), 401 без токена,
409 если занято — повтори. **Вызывай после коммита своей транзакции reset**, не изнутри неё (иначе возможна взаимная блокировка).

Мои ответы на ошибки booking-service: 5xx/таймаут (5 с)/401/непонятное тело → операция откладывается, сверка повторит; наружу 5xx не отдаю.

## 4. Переменные окружения для payment-service в docker-compose.yml
```yaml
  payment-service:
    build: ./payment-service
    restart: unless-stopped
    depends_on:
      db:
        condition: service_healthy
    environment:
      TEAM_TOKEN: ${TEAM_TOKEN}
      PAYMENT_DATABASE_URL: postgresql+asyncpg://postgres:postgres@db:5432/payment_db
      BOOKING_SERVICE_URL: http://booking-service:8000
      PAYMENT_URL: ${PAYMENT_URL}          # внешняя платёжка преподавателя
      # необязательные (значения по умолчанию):
      # WEB_CONCURRENCY: 1                 # uvicorn workers
      # HTTP_TIMEOUT_SECONDS: 5
      # RECONCILE_INTERVAL_SECONDS: 5
      # RECONCILE_AFTER_SECONDS: 10
      # CREATING_FAIL_AFTER_SECONDS: 30
    expose:
      - "8000"
```
payment-service открывает до 60 соединений к Postgres (пул 20+20 и пул логов 10+10) — вместе с пулом
booking-service уложись в `max_connections` (по умолчанию 100) или подними его в `db` (`command: postgres -c max_connections=200`).
Сервис слушает порт 8000, есть `GET /health` (в Dockerfile уже есть HEALTHCHECK). Все переменные — в `.env.example`.
`PAYMENT_DATABASE_URL` можно передать и как `DATABASE_URL`.

## 5. Как проверить связку
1. Мои тесты против заглушки (должны быть зелёными у тебя тоже):
   `ticket-service/payment-service/scripts/test.sh`
2. Мои тесты против **твоего настоящего** booking-service (проверяют контракт 4.3 и полный путь оплаты):
   ```bash
   # booking-service запущен и доступен из docker (например, через docker compose up booking-service db)
   LIVE_BOOKING_URL=http://<адрес booking-service> TEAM_TOKEN=<токен> \
     ticket-service/payment-service/scripts/test.sh tests/test_live_booking.py -v
   ```
3. Полный путь руками после `docker compose up`:
   ```bash
   curl -X POST https://student7.softclub.tj/test/reset -H "X-Team-Token: $TEAM_TOKEN" -H 'Content-Type: application/json' -d '{"seats": 10, "hold_seconds": 300}'
   curl -X POST https://student7.softclub.tj/bookings -H 'Content-Type: application/json' -d '{"seat_id": 1}'   # → 201, id
   curl -X POST https://student7.softclub.tj/bookings/<id>/pay                                                 # → 202
   curl https://student7.softclub.tj/internal/reset -X POST                                                    # → должен быть закрыт прокси
   ```
4. Нагрузка: `loadtest/locustfile_payment.py` (описано в docs/TESTING.md).

## 6. Правила для тебя
- Работай в ветке `ysuf/booking-service`, в `main` — только через Pull Request.
- Все изменения записывай в `docs/CHANGELOG.md` (формат из раздела 3 ТЗ) в том же коммите, что и код.
- Если нужно изменить контракт 4.3 — сначала договариваемся, потом правим `docs/API.md`.
- Мои файлы (`payment-service/`, `loadtest/locustfile_payment.py`) не меняй без меня; если нашёл баг — напиши.

## 7. Фронтенд (добавлен после сдачи бэкенда)
Фронт в `frontend/` (React + Vite, nginx в контейнере), описание в `docs/FRONTEND.md`. Я поменял два твоих файла:
- `docker-compose.yml`: сервис `frontend` (`build: ./frontend`, `restart: unless-stopped`, сеть `api`, healthcheck в Dockerfile); `proxy` теперь ждёт `frontend: condition: service_healthy`.
- `proxy/routes.caddy`, блок `primary`: перед финальным `respond 404` добавлено правило `GET|HEAD /`, `/favicon.svg`, `/assets/*` → `frontend:80`. Остальные правила не тронуты: API-пути идут туда же, куда раньше, `/internal/*`, `/health`, `/docs` по-прежнему 404. На `student8` фронта нет.

Проверь у себя: `docker compose up --build`, затем открой `http://127.0.0.1:8080/`.

## 8. Деплой на сервер с nginx
`student7` и `student8` стоят за Cloudflare, а на сервере уже работает nginx: сейчас на домены отвечают старые Next.js и Django. Поэтому Caddy не может сам занять 80/443. Я добавил режим «за nginx», описан в `docs/DEPLOY.md`, раздел «Сервер, где уже работает nginx». На сервере достаточно заполнить `.env` и запустить `sh scripts/deploy-nginx.sh`. Твой `compose.prod.yml` я не трогал, он остаётся для сервера без nginx.

