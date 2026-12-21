# ТЗ команды: сервис продажи билетов

**Команда:**
| Человек | Зона | Сервис | Домен |
|---|---|---|---|
| **Ysuf** | Зал: места и брони | `booking-service` | `student7.softclub.tj` (основной, его выбираем в проверке) |
| **Yahyo** | Транзакции: оплата, webhook, возвраты | `payment-service` | `student8.softclub.tj` |

**Стек:** FastAPI, PostgreSQL, Docker Compose.
**Репозиторий:** один GitHub на двоих, коммиты от обоих.

> ❗ **Главное правило команды:** любое изменение API, таблиц, переменных окружения, логики или договорённостей **записывается в папку `docs/`** в том же коммите, что и код. Изменения без записи в `docs/` не принимаются. Подробности в разделе 3.

---

## 1. Архитектура

```
                   Проверка преподавателя / клиенты
                                │
             https://student7.softclub.tj   (весь публичный API)
                                │
                     proxy (nginx или Caddy, HTTPS)
           ┌────────────────────┴─────────────────────┐
  /seats                                    /bookings/{id}/pay
  /bookings, /bookings/{id}                 /webhooks/payment
  /test/reset
           │                                          │
   booking-service (Ysuf)  ◄──── internal HTTP ────►  payment-service (Yahyo) ───► внешний платёжный
           │                                          │                              сервис преподавателя
       booking_db                                payment_db
           └──────────── один контейнер PostgreSQL ───┘

   https://student8.softclub.tj → payment-service (второй домен, для демонстрации)
```

**Важно:**
- Автопроверка шлёт **все** запросы на один домен, `student7`. Поэтому прокси на `student7` направляет `/pay` и `/webhooks/payment` в payment-service.
- Пути `/internal/*` **никогда не открываются наружу** через прокси. Они доступны только внутри docker-сети.
- У каждого сервиса своя база данных. Чужую базу сервис не читает, только вызывает API другого сервиса.

---

## 2. Структура репозитория

```
ticket-service/
├── .gitignore              # .env, __pycache__, venv
├── .env.example            # без настоящих секретов
├── docker-compose.yml      # Ysuf
├── README.md               # оба
│
├── proxy/                  # Ysuf: nginx.conf или Caddyfile, HTTPS
├── db/                     # Ysuf: init.sql (создаёт booking_db и payment_db)
│
├── booking-service/        # Ysuf: свой Dockerfile, requirements.txt, app/
├── payment-service/        # Yahyo: свой Dockerfile, requirements.txt, app/
│
├── loadtest/               # оба: locustfile.py
│
└── docs/                   # оба, ОБЯЗАТЕЛЬНО
    ├── CHANGELOG.md
    ├── API.md
    ├── DB.md
    ├── RULES.md
    ├── DECISIONS.md
    ├── DEPLOY.md
    └── TESTING.md
```

Внутреннюю структуру своего сервиса каждый делает сам.

---

## 3. Правила ведения `docs/`

| Файл | Что хранится | Кто пишет |
|---|---|---|
| `CHANGELOG.md` | **Каждое** изменение (формат ниже) | Оба |
| `API.md` | Публичный API (из ТЗ) и **внутренний контракт** между сервисами. Меняется только после договорённости обоих | Оба |
| `DB.md` | Таблицы, поля, индексы, ограничения каждой базы | Каждый свою базу |
| `RULES.md` | Как реализовано каждое из 7 правил, по 1–2 предложения. **Это нужно сдать** | Ysuf: правила 1, 2, 3, 6 (booking). Yahyo: правила 4, 5, 7, 6 (payment) |
| `DECISIONS.md` | Почему выбрано именно так (блокировки, индексы, идемпотентность). Пригодится на защите | Оба |
| `DEPLOY.md` | Сервер, домены, HTTPS, команды запуска и перезапуска | Ysuf |
| `TESTING.md` | Как запускать нагрузочный тест, результаты, найденные баги | Оба |

### Формат записи в `CHANGELOG.md`
```markdown
## 2026-12-22 — Ysuf
**Что:** добавлен POST /bookings
**Зачем:** неделя 1, правила 1–2
**Затронуто:** API (публичный), DB (таблица bookings, индекс uq_active_booking_per_seat)
**Важно для напарника:** бронь возвращается в формате из API.md, expires_at в UTC
```

### Что обязательно записывать
- Новый или изменённый endpoint (публичный или internal).
- Новая таблица, поле или индекс.
- Новая переменная окружения (одновременно добавить её в `.env.example`).
- Изменение статусов или логики переходов.
- Найденный баг и его причина. Пригодится на защите, в задании «найти ошибку».
- Результаты каждого запуска автопроверки: что прошло, что нет, что исправили.

---

## 4. Общие договорённости (делаем ВМЕСТЕ в первый день)

### 4.1. Переменные окружения (`.env`)
```env
# общие
TEAM_TOKEN=
HOLD_SECONDS=300

# booking-service
BOOKING_DATABASE_URL=postgresql+asyncpg://postgres:postgres@db:5432/booking_db
PAYMENT_SERVICE_URL=http://payment-service:8000

# payment-service
PAYMENT_DATABASE_URL=postgresql+asyncpg://postgres:postgres@db:5432/payment_db
BOOKING_SERVICE_URL=http://booking-service:8000
PAYMENT_URL=            # внешний платёжный сервис преподавателя
```
> Если преподаватель требует именно `DATABASE_URL`, каждому сервису передаём его через `environment:` в docker-compose.

### 4.2. Время
- Везде **UTC**. В Postgres используем `timestamptz`, в Python `datetime.now(timezone.utc)`.
- Проверку «истекла ли бронь» делаем **по времени базы данных** (`now()`) внутри транзакции.

### 4.3. Внутренний API (контракт между сервисами)
Все внутренние запросы передают заголовок `X-Team-Token`. Без него ответ 401.

**booking-service отдаёт (делает Ysuf):**

| Метод | Путь | Тело | Ответ |
|---|---|---|---|
| GET | `/internal/bookings/{id}` | — | 200 `{id, seat_id, status, expires_at}` с учётом истечения / 404 |
| POST | `/internal/bookings/{id}/confirm` | `{"payment_id": "p-481"}` | см. ниже |
| POST | `/internal/bookings/{id}/mark-refunded` | `{"payment_id": "p-481"}` | 200 / 404 |

`confirm` выполняется **атомарно в одной транзакции** с `SELECT … FOR UPDATE` по брони:

| Ситуация | Действие | Ответ |
|---|---|---|
| бронь `held` и `expires_at > now()` | бронь → `paid`, сохранить `paid_payment_id`, место → `sold` | 200 `{"result": "paid"}` |
| бронь уже `paid` **этим же** `payment_id` | ничего | 200 `{"result": "paid"}` (идемпотентно) |
| бронь уже `paid` **другим** платежом | ничего | 200 `{"result": "refund_required"}` |
| бронь истекла / `expired` / `refunded` | бронь → `expired` (если ещё не), место → `free`, если оно ещё не продано | 200 `{"result": "refund_required"}` |
| брони нет | — | 404 |

`mark-refunded`: если бронь **не** `paid`, ставим её в `refunded`. Если бронь `paid` (возвращали лишний платёж), статус не меняется.

**payment-service отдаёт (делает Yahyo):**

| Метод | Путь | Тело | Ответ |
|---|---|---|---|
| POST | `/internal/reset` | — | 200, очищает таблицы payment_db |

---

## 5. 👤 Ysuf: booking-service («Зал»)

**Правила:** 1, 2, 3 и 6 (для своей части).
**Основная нагрузка:** неделя 1 (10 баллов), инфраструктура и деплой.

### 5.1. База `booking_db`
- `seats`: `id`, `status` (`free`/`held`/`sold`).
- `bookings`: `id` (UUID), `seat_id`, `status` (`held`/`paid`/`expired`/`refunded`), `expires_at` (timestamptz), `paid_payment_id`, `created_at`.
- `settings`: хранит `hold_seconds` после `/test/reset`.
- **Частичный уникальный индекс:** одна активная бронь на место (`UNIQUE (seat_id) WHERE status IN ('held','paid')`). Это страховка на уровне БД для правила 2.
- `CHECK` на допустимые значения статусов.
- Все таблицы и индексы описать в `docs/DB.md`.

### 5.2. Публичные endpoints

| Endpoint | Требования |
|---|---|
| `GET /seats` | 200, список всех мест `[{id, status}]`. Если бронь места истекла, место показывается как `free` |
| `POST /bookings` `{"seat_id": N}` | Транзакция: `SELECT … FOR UPDATE` по месту → если истекла старая бронь, сначала освободить → если место `free`, создать бронь `held`, место → `held`. **201** бронь. Нет места → **404**. Занято → **409** |
| `GET /bookings/{id}` | 200 бронь. Просроченная `held` **сразу** отдаётся как `expired`. Нет брони → 404 (неправильный UUID тоже 404, не 422) |
| `POST /test/reset` `{"seats": 100, "hold_seconds": 10}` | Проверить `X-Team-Token` → 401. В транзакции удалить все брони и места, создать места `1..seats`, сохранить `hold_seconds`. Вызвать `payment-service /internal/reset`. 200 |

**Формат брони** (строго как в ТЗ):
```json
{"id": "uuid", "seat_id": 15, "status": "held", "expires_at": "2027-01-11T09:05:00Z"}
```

### 5.3. Истечение брони (правило 3)
- **Ленивое:** при каждом чтении и бронировании проверять `expires_at <= now()`, такую бронь переводить в `expired`, а место в `free`.
- **Фоновое:** задача раз в 1–2 секунды переводит все просроченные `held` в `expired`. Это делается одним `UPDATE` в транзакции.
- UUID генерировать `uuid4()`: он не повторяется и после reset.

### 5.4. Внутренний API
Реализовать по контракту из раздела 4.3. **`confirm` самое важное место**: от него зависят правила 1, 4, 5 и 7.

### 5.5. Инфраструктура
- `docker-compose.yml`: `db` (postgres:16, volume, healthcheck), `booking-service`, `payment-service`, `proxy`. Сервисы стартуют только после `db: condition: service_healthy`. Для всех `restart: unless-stopped`.
- `db/init.sql`: создаёт `booking_db` и `payment_db`.
- `proxy/`: HTTPS для `student7.softclub.tj` и `student8.softclub.tj`, маршрутизация по разделу 1. `/internal/*` закрыт.
- Деплой на сервер. **Домены отправить преподавателю на первой неделе.**
- Всё описать в `docs/DEPLOY.md`.

### 5.6. Нагрузка (правило «500 запросов, без 5xx»)
- Пул соединений к БД (например, `pool_size=20, max_overflow=30`) и несколько uvicorn workers.
- Ловить ошибки уникального индекса и сериализации. Отдавать **409, а не 500**.
- `loadtest/locustfile.py`: 500 пользователей одновременно бронируют одно место → ровно одна бронь 201, остальные 409.

### 5.7. Критерии готовности
- [ ] 500 параллельных `POST /bookings` на одно место дают ровно один 201.
- [ ] Через `hold_seconds` бронь `expired`, место `free`, его можно снова забронировать.
- [ ] `/test/reset` без токена отвечает 401.
- [ ] `docker kill booking-service` → `docker compose up` → данные корректны.
- [ ] Ни одного 5xx под нагрузкой.
- [ ] `docs/API.md`, `DB.md`, `RULES.md` (1, 2, 3), `DEPLOY.md` заполнены.

---

## 6. 👤 Yahyo: payment-service («Транзакции»)

**Правила:** 4, 5, 7 и 6 (для своей части).
**Основная нагрузка:** недели 2–3 (30 баллов).

### 6.1. База `payment_db`
- `payments`: `id` (локальный), `booking_id`, `external_payment_id` (уникальный), `status` (`creating`/`processing`/`succeeded`/`failed`/`refunded`), `counted` (засчитан ли), `created_at`, `updated_at`.
- **Частичный уникальный индекс:** не больше одного платежа в процессе на бронь (`UNIQUE (booking_id) WHERE status IN ('creating','processing')`). Это защита от второго списания при повторном `/pay`.
- `webhook_log`: каждый полученный webhook (сырое тело, заголовки без токена, время, результат обработки).
- `outgoing_log`: каждый запрос к внешней платёжке (метод, URL, тело, код ответа, ответ, время).
- Всё описать в `docs/DB.md`.

### 6.2. `POST /bookings/{id}/pay` (правило 4)
1. Запросить `GET /internal/bookings/{id}` у booking-service. Брони нет → **404**. Статус не `held` или бронь истекла → **409**.
2. В транзакции попытаться вставить платёж `creating`. Если уникальный индекс не даёт (платёж уже в процессе), вернуть **202** и текущую бронь **без нового списания**.
3. Вызвать внешний `POST {PAYMENT_URL}/payments` `{"order_id": booking_id, "amount": 100}` с `X-Team-Token`. Сохранить `external_payment_id`, статус → `processing`. Запрос записать в лог.
4. Ответ **202** + бронь.
5. Если внешний сервис не ответил или упал, **не создавать второй платёж вслепую**. Сначала проверить через `GET /payments?order_id=…`.

> Если платёж `failed`, бронь остаётся `held`, и пользователь может снова вызвать `/pay`. Индекс это разрешает, потому что `failed` не попадает в условие.

### 6.3. `POST /webhooks/payment` (правила 4, 5)
1. **Сначала записать в `webhook_log`**, потом всё остальное.
2. Проверить `X-Team-Token` → **401**.
3. `order_id` неизвестен booking-service → **404**.
4. `SELECT … FOR UPDATE` по платежу (по `external_payment_id`, если его нет, то по `order_id`). Если платёж уже в финальном статусе, **ничего не делать, вернуть 200**. Повторный webhook не даёт двойного учёта.
5. По статусу:
   - `succeeded` → `POST /internal/bookings/{id}/confirm`:
     - `paid` → платёж `succeeded`, `counted = true`.
     - `refund_required` → внешний `POST /refunds` `{"payment_id"}` → платёж `refunded` → `POST /internal/bookings/{id}/mark-refunded`.
   - `failed` → платёж `failed`, бронь не трогать.
6. Ответить **200**.

### 6.4. Сверка (reconciliation), правила 6 и 7
Фоновая задача раз в 5–10 секунд:
- Платежи `creating`/`processing` старше N секунд → `GET {PAYMENT_URL}/payments?order_id=…` → обработать так же, как webhook (общая функция!). Это покрывает потерянные webhook и падение приложения посреди операции.
- Возвраты, которые начали, но не завершили, повторить.
- **Цель правила 7:** у каждой `paid` брони ровно один невозвращённый `succeeded` платёж, у остальных броней таких нет.

### 6.5. Надёжность
- Таймауты на все HTTP-запросы (например, 10 с). Ни один запрос не должен длиться дольше 30 с.
- Ошибка внешнего сервиса не должна превращаться в **5xx** у нас.
- Каждое изменение состояния делать в транзакции **до** ответа клиенту.
- Помнить, что основная версия платёжки на проверке может слать дубли, webhook раньше ответа на `POST /payments`, webhook с опозданием или вообще не прислать его.

### 6.6. Критерии готовности
- [ ] 100 параллельных `/pay` по одной брони создают **один** платёж, все ответы 202.
- [ ] Повторный webhook ничего не меняет.
- [ ] Webhook `succeeded` после истечения брони: полный возврат, бронь `refunded`.
- [ ] Webhook без токена отвечает 401.
- [ ] `failed` → бронь `held`, повторная оплата работает.
- [ ] `docker kill payment-service` во время оплат → после перезапуска сверка доводит всё до корректного состояния.
- [ ] Все запросы и webhook есть в логах.
- [ ] `docs/API.md`, `DB.md`, `RULES.md` (4, 5, 7) заполнены.

---

## 7. Полный путь запроса (обязаны знать ОБА, это задание 1 на защите)

```
Клиент → POST /bookings {seat_id:15}         → booking: FOR UPDATE seat → бронь held → 201
Клиент → POST /bookings/{id}/pay             → payment: проверка брони → платёж creating → внешний POST /payments → 202
Платёжка → POST /webhooks/payment succeeded  → payment: лог → токен → FOR UPDATE платёж
                                             → booking /internal/confirm (FOR UPDATE бронь)
                                                ├─ успела → paid + sold
                                                └─ истекла → payment: POST /refunds → mark-refunded
Время вышло без оплаты                        → booking: бронь expired, место free
```

---

## 8. План по неделям

| Неделя | Ysuf | Yahyo | Вместе |
|---|---|---|---|
| **1** | Места, брони, истечение, reset, docker-compose, proxy, HTTPS, деплой | Каркас payment-service, клиент к внешней платёжке, таблицы, логи, `/internal/reset` | Контракт в `docs/API.md`, `.env.example`, домены преподавателю |
| **2** | `/internal/confirm`, `/internal/mark-refunded`, нагрузочный тест броней | `/pay`, webhook, возвраты | Общий тест полного пути с локальной платёжкой |
| **3** | Исправления по отчётам, правило 6 для booking | Сверка, правило 7, правило 6 для payment | Нагрузочный тест полного пути, `docker kill` под нагрузкой, `README`, `RULES.md` |
| **Защита** | Разобрать код Yahyo | Разобрать код Ysuf | Тренировать задания: «удалили строку», «найди баг» |

---

## 9. Правила работы с Git
- Ветки: `ysuf/<задача>` и `yahyo/<задача>`, в `main` только через Pull Request.
- Напарник смотрит PR, особенно если затронут `docs/API.md`.
- Коммиты понятные: `booking: add POST /bookings with row lock`.
- `.env` **никогда** не коммитим, только `.env.example`.
- Каждый PR содержит запись в `docs/CHANGELOG.md`.

---

## 10. Чек-лист сдачи
- [ ] HTTPS на `student7.softclub.tj` (и `student8.softclub.tj`).
- [ ] GitHub с коммитами обоих.
- [ ] `docker compose up` запускает всё одной командой.
- [ ] `.env.example`, `.env` в `.gitignore`.
- [ ] Нагрузочный тест в `loadtest/` (Locust или k6).
- [ ] `README.md` с инструкцией запуска.
- [ ] `docs/RULES.md`: все 7 правил по 1–2 предложения.
