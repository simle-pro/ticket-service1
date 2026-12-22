# DB — таблицы, поля, индексы

## booking_db (Ysuf)
Контейнер PostgreSQL выполняет [init.sql](../db/init.sql) при первом создании тома. Роли `booking` и `payment` владеют своими базами. Подключение каждой роли ко второй базе запрещено. [Схема зала](../booking-service/app/infrastructure/schema.sql) применяется при запуске приложения под общей блокировкой инициализации. Времена хранятся в UTC.

### `seats` и `settings`

| Таблица и поле | Тип | Назначение |
| --- | --- | --- |
| `seats.film_id` | smallint NOT NULL | Фильм от 1 до 4, первая часть первичного ключа |
| `seats.id` | integer NOT NULL | Положительный номер места внутри фильма, вторая часть первичного ключа |
| `seats.status` | text NOT NULL | CHECK разрешает `free`, `held` или `sold`. Начальное значение `free` |
| `settings.id` | boolean PK | CHECK допускает только true, поэтому строка одна |
| `settings.hold_seconds` | integer NOT NULL | Положительный срок для новых броней |

При первой вставке настроек для каждого из четырёх фильмов создаётся по 100 мест. Повторный запуск сохраняет настройки и брони. Сброс выполняет `TRUNCATE bookings, seats`, заполняет места для всех фильмов через `generate_series` и обновляет общий срок брони в одной транзакции.

### `bookings`

| Поле | Тип | Назначение |
| --- | --- | --- |
| `id` | uuid PK | UUIDv4, создаётся заново даже после сброса |
| `film_id` | smallint NOT NULL | Номер фильма, по умолчанию 1 |
| `seat_id` | integer NOT NULL | Вместе с `film_id` образует внешний ключ на `seats(film_id, id)` |
| `status` | text NOT NULL | CHECK `ck_booking_status_v2`: `held`, `paid`, `expired`, `refunded`, `cancelled` |
| `expires_at` | timestamptz NOT NULL | Крайний срок оплаты |
| `created_at` | timestamptz NOT NULL | Время создания по часам PostgreSQL |
| `paid_payment_id` | text NULL | Локальный идентификатор засчитанного платежа Яхьё |
| `paid_at` | timestamptz NULL | Момент успешного подтверждения |
| `valid_until` | timestamptz NULL | Конец билета. Для бессрочного билета остаётся NULL |
| `is_active` | boolean NOT NULL | Удерживает ли эта запись место до освобождения |
| `refund_payment_id` | text NULL | У отменённого оплаченного билета: платёж, который нужно вернуть. `paid_at` при этом сохраняется для истории |
| `cancelled_at` | timestamptz NULL | Когда бронь отменил покупатель или админ |

`ck_booking_activity_v2` требует активности для `held` и запрещает её для `expired`, `refunded` и `cancelled`. У `paid` флаг зависит от срока билета. `ck_booking_payment_v2` проверяет наличие платежа и времени оплаты у `paid`, порядок дат, и разрешает `paid_at` у неоплаченного статуса только вместе с `refund_payment_id` (билет вернули).

При первом запуске новой версии `schema.sql` обновляет прежнюю схему в одной транзакции под блокировкой инициализации. Существующие места и брони получают `film_id = 1` с сохранением статусов, платежей и сроков. Для фильмов 2–4 копируются номера кресел со статусом `free`. Повторные запуски пропускают эту миграцию. Для баз без поддержки отмены скрипт также добавляет её поля и ограничения `_v2`.

| Индекс | Колонки и условие | Назначение |
| --- | --- | --- |
| `uq_active_booking_per_film_seat` | UNIQUE `(film_id, seat_id) WHERE is_active` | Одна активная бронь каждого кресла на конкретный фильм и произвольное число исторических записей |
| `ix_held_expiry` | `(expires_at) WHERE is_active AND status = 'held'` | Поиск истёкших броней |
| `ix_ticket_expiry` | `(valid_until) WHERE is_active AND status = 'paid' AND valid_until IS NOT NULL` | Поиск закончившихся билетов |

## payment_db (Yahyo)

Схема создаётся миграцией Alembic `payment-service/migrations/versions/0001_initial.py`
(контейнер выполняет `alembic upgrade head` перед запуском uvicorn). Все времена — `timestamptz`, UTC, `now()` базы.

### `payments`
| Поле | Тип | Описание |
|---|---|---|
| `id` | uuid PK | локальный id платежа; его же передаём в booking-service как `payment_id` |
| `booking_id` | uuid NOT NULL | бронь (= `order_id` во внешней платёжке) |
| `external_payment_id` | varchar(128) UNIQUE NULL | id платежа во внешней платёжке; NULL, пока статус `creating` |
| `status` | varchar(16) NOT NULL | `creating` / `processing` / `succeeded` / `failed` / `refunded` |
| `counted` | bool NOT NULL default false | деньги засчитаны за бронь (confirm ответил `paid`) |
| `needs_refund` | bool NOT NULL default false | `succeeded`, но confirm ответил `refund_required` — деньги надо вернуть |
| `booking_marked_refunded` | bool NOT NULL default false | после возврата booking-service уведомлён через `mark-refunded` |
| `created_at` | timestamptz default now() | |
| `updated_at` | timestamptz default now() | меняется при каждом UPDATE; по нему сверка ищет «зависшие» платежи |

Ограничения и индексы:
| Имя | Что | Зачем |
|---|---|---|
| `uq_payments_active_per_booking` | `UNIQUE (booking_id) WHERE status IN ('creating','processing')` | правило 4: второй платёж в процессе по той же брони не вставится → второго списания нет. `failed` не попадает в условие → после неудачи можно платить снова |
| `uq_payments_counted_per_booking` | `UNIQUE (booking_id) WHERE counted` | правило 7: максимум один засчитанный платёж на бронь |
| `payments_external_payment_id_key` | `UNIQUE (external_payment_id)` | один внешний платёж = одна строка (дубли webhook не создают строк) |
| `ck_payments_status` | `CHECK status IN (...)` | только допустимые статусы |
| `ck_payments_counted_succeeded` | `CHECK (NOT counted OR status='succeeded')` | засчитанным может быть только успешный платёж |
| `ck_payments_counted_xor_refund` | `CHECK (NOT (counted AND needs_refund))` | платёж не может быть одновременно засчитан и подлежать возврату |
| `ix_payments_booking_id` | `(booking_id)` | поиск платежей брони (webhook по order_id) |
| `ix_payments_status_updated_at` | `(status, updated_at)` | сверка: «платежи в статусе X старше N секунд» |

Состояния платежа:
```
creating ──(внешний POST /payments ок)──► processing ──webhook/сверка failed──► failed (финал)
   │                                          │
   └──(сверка: во внешней платёжке нет)──► failed     └──succeeded → confirm
                                                          ├─ paid ───────────► succeeded, counted=true (финал)
                                                          └─ refund_required ► succeeded, needs_refund=true
                                                                                 └─ POST /refunds ► refunded
                                                                                      └─ mark-refunded ► booking_marked_refunded=true (финал)
```

### `webhook_log`
Каждый входящий `POST /webhooks/payment`, записывается **первым действием**, до проверки токена.
| Поле | Тип | Описание |
|---|---|---|
| `id` | bigserial PK | |
| `received_at` | timestamptz default now() | |
| `remote_addr` | varchar(64) | IP отправителя |
| `headers` | jsonb | все заголовки, **кроме** `X-Team-Token`, `Authorization`, `Proxy-Authorization`, `Cookie` |
| `body` | text | сырое тело как пришло |
| `token_ok` | bool | токен верный? |
| `response_status` | int | что ответили (200/401/404/400) |
| `result` | text | итог обработки (`paid`, `refund_done`, `already_final`, …) |
| `processed_at` | timestamptz | когда закончили |

Индекс: `ix_webhook_log_received_at (received_at)`.

### `outgoing_log`
Каждый исходящий HTTP-запрос: к внешней платёжке (`target='gateway'`) и к booking-service (`target='booking'`).
Запросы к платёжке: строка вставляется **до** запроса и дополняется ответом после, поэтому видно даже запрос, во время
которого сервис упал. Запросы к booking-service: одна готовая строка после ответа, записывается пачками (D-P22).
| Поле | Тип | Описание |
|---|---|---|
| `id` | bigserial PK | |
| `target` | varchar(16) CHECK in (`gateway`,`booking`) | куда |
| `method`, `url` | | |
| `request_body` | text | тело запроса (токен в заголовке, в лог не попадает) |
| `response_status` | int NULL | код ответа; NULL — ответа нет |
| `response_body` | text | первые 10 000 символов |
| `error` | text | таймаут / ошибка соединения |
| `duration_ms` | int | |
| `started_at`, `finished_at` | timestamptz | |

Индекс: `ix_outgoing_log_started_at (started_at)`.

`POST /internal/reset` делает `TRUNCATE payments, webhook_log, outgoing_log RESTART IDENTITY`.

## auth_db (auth-service)
Создаётся `db/init.sql` (роль `auth`). Сервис создаёт таблицы при запуске под транзакционной блокировкой. Если в `user_bookings` ещё нет `film_id`, сервис добавляет этот столбец, сохраняя прежние привязки за фильмом 1.

| Таблица | Колонки |
|---|---|
| `users` | `id` uuid PK, `username`, `username_key` (lower, UNIQUE), `password_hash` (scrypt n=2^14, r=8, p=1, соль 16 байт), `role` (`buyer`/`admin`, CHECK), `blocked`, `created_at` |
| `user_bookings` | `booking_id` uuid PK, `user_id` → users (CASCADE, индекс), `film_id` от 1 до 4, `seat_id`, `created_at`. Текущий статус хранится в booking_db |
| `cancel_jobs` | `booking_id` uuid PK, `window_seconds` (NULL — без ограничения), `attempts`, `updated_at` — отмена, у которой ещё не вернули деньги; фоновая задача повторяет её каждые 10 с |

Если `postgres_data` создан до появления auth-service, `init.sql` больше не запускается. Тогда базу нужно создать вручную один раз:
```sh
docker compose exec -T db psql -U postgres -v pw="$AUTH_DB_PASSWORD" <<'SQL'
CREATE ROLE auth LOGIN PASSWORD :'pw';
CREATE DATABASE auth_db OWNER auth;
REVOKE ALL ON DATABASE auth_db FROM PUBLIC;
SQL
```

