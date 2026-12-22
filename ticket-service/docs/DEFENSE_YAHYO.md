# DEFENSE_YAHYO — подготовка к защите payment-service

Владелец: Yahyo. Зона: «Транзакции» (ТЗ: раздел 6, контракт 4.3, путь запроса 7). Правила: 4, 5, 6, 7.
Документ описывает **только то, что реально делает код** в `payment-service/` (ветка `yahyo/payment-service`,
тег `payment-v1.0.0`). Номера строк указаны по состоянию на момент написания — после правок они могут сдвинуться,
поэтому рядом всегда указано имя функции/конструкции (ищите по нему через `grep -n`).

> **Состояние кода:** документ описывает версию **payment-v1.0.0** (коммит `17`): вызовы booking-service пишутся в
> `outgoing_log` **одной строкой после вызова, пачками** (`BatchLogWriter`), пул логов 10+10, пул httpx до 1000 соединений
> (почему — D-P22 в DECISIONS.md).

Как проверялась таблица из раздела 3: каждую «удалённую строку» по очереди вносили в **копию** кода и запускали весь
набор тестов (кроме долгого `tests/test_crash.py`) против отдельной тестовой базы. В таблице записано, какие тесты
**действительно упали**. Если не упал ни один — так и написано.

---

## 0. Шпаргалка в 10 строк

1. `POST /bookings/{id}/pay` → спросить бронь → **INSERT `creating` + COMMIT** → `POST /payments` → сохранить внешний id (`processing`) → 202.
2. Второй/параллельный `/pay` упирается в **частичный уникальный индекс** `uq_payments_active_per_booking` → `IntegrityError` → 202 без списания (правило 4).
3. Потерян ответ платёжки → только `GET /payments?order_id=`, **второй POST никогда** (`app/payflow.py:start_external_payment`).
4. `POST /webhooks/payment` → **сначала** `webhook_log` → токен (401) → JSON (400) → бронь есть? (404) → общая функция.
5. Общая функция `app/processing.py:handle_gateway_result` — её зовут webhook, `/pay` и сверка (D-P10).
6. Каждый шаг = своя транзакция с `SELECT … FOR UPDATE` по строке платежа (`_lock`), финальный платёж → `already_final` (правило 5).
7. `succeeded` → `confirm` в booking-service: `paid` → `counted=true`; иначе `needs_refund=true` → `POST /refunds` → `refunded` → `mark-refunded`.
8. Каждое изменение коммитится **до** ответа клиенту; наружу никогда не уходит 5xx.
9. Сверка (`app/reconciler.py`) каждые 5 с: зависшие `creating/processing`, незаконченные confirm/refund/mark-refunded, дубли платёжки.
10. Время — только UTC: `timestamptz`, `now()` базы, `app/timeutil.py:utcnow()`.

---

## 1. Каждый файл и каждая функция простыми словами

### 1.1. Инфраструктура

**`Dockerfile`**
- Образ `python:3.12-slim`, ставит `requirements.txt`, копирует код.
- `useradd --system --uid 10001 app` + `USER app` — сервис работает **не от root**.
- `HEALTHCHECK` — раз в 10 с дёргает `GET /health` через `urllib`.
- `CMD`: `alembic upgrade head && exec uvicorn app.main:app ... --workers ${WEB_CONCURRENCY:-1} --timeout-graceful-shutdown 10`.
  Сначала миграции, потом сервер; по умолчанию один воркер (D-P8).

**`requirements.txt`** — FastAPI, uvicorn, SQLAlchemy (async), asyncpg, httpx, pydantic-settings, alembic, pytest, pytest-asyncio. Версии зафиксированы.

**`alembic.ini`, `migrations/env.py`**
- `_url()` — адрес базы: из `config.attributes["url"]` (так делают тесты) или из настроек.
- `_run_async()` — подключается и берёт `pg_advisory_lock(727001)`: если стартуют несколько реплик, мигрирует только одна за раз; потом `pg_advisory_unlock`.
- `_run()` — обычный запуск миграций Alembic в транзакции.

**`migrations/versions/0001_initial.py`**
- `upgrade()` создаёт 3 таблицы: `payments`, `webhook_log`, `outgoing_log`, все ограничения и индексы (см. `models.py`).
  **Важно:** настоящая схема в базе создаётся именно этой миграцией (и в контейнере, и в тестах — `tests/conftest.py:migrated_db`), а не `models.py`.
- `downgrade()` удаляет таблицы.

**`scripts/test.sh`** — собирает образ, поднимает `postgres:16-alpine` (`paytest-db`) в сети `paynet`, запускает pytest внутри контейнера.

**`pytest.ini`** — `asyncio_mode = auto`, тесты в `tests/`.

### 1.2. `app/config.py`
- `Settings` — все настройки из переменных окружения:
  - `team_token` — общий секрет `X-Team-Token` (входящий и исходящий).
  - `payment_database_url` — читается из `PAYMENT_DATABASE_URL` **или** `DATABASE_URL` (`AliasChoices`).
  - `booking_service_url`, `payment_url` (платёжка преподавателя), `payment_amount = 100`.
  - Время: `http_timeout_seconds = 5` (один запрос ≤ 2×5 = 10 с), `pay_budget_seconds = 25` (весь `/pay`),
    `pay_external_budget_seconds = 12` (внешняя часть `/pay`), `webhook_budget_seconds = 22`.
  - Сверка: `reconcile_enabled`, `reconcile_interval_seconds = 5`, `reconcile_after_seconds = 10`, `creating_fail_after_seconds = 30`.
  - БД: `db_pool_size = 20`, `db_max_overflow = 20`, `log_db_pool_size = 10` (в коммите `16` было 5), `log_db_max_overflow = 10`, `lock_timeout_ms = 15000`.
- `get_settings()` — создаёт `Settings` один раз (`@lru_cache`).

### 1.3. `app/db.py`
- `make_engine(settings)` — основной пул соединений (20+20, `pool_pre_ping`, ждать соединение ≤ 10 с).
- `make_log_engine(settings)` — **отдельный маленький пул** только для логов (`pool_timeout=3`). Зачем: запись лога не должна ждать, пока
  основной пул занят запросами, которые ждут блокировку строки (D-P21).
- `make_sessionmaker(engine)` — фабрика сессий, `expire_on_commit=False` (после коммита объект можно читать без нового запроса).
- `set_lock_timeout(session, ms)` — `SET LOCAL lock_timeout = ...`: ждать блокировку строки не вечно; `LOCAL` = только до конца транзакции.

### 1.4. `app/timeutil.py`
- `utcnow()` — «сейчас» в UTC с часовым поясом (`datetime.now(timezone.utc)`). Единственный способ взять время в Python-коде сервиса.
- `parse_utc(value)` — разбирает ISO-строку (`Z` → `+00:00`); если пояс не указан, считает UTC; плохая строка → `None`.

### 1.5. `app/security.py`
- `token_ok(expected, received)` — проверка `X-Team-Token`. Пустой настроенный токен или пустой полученный → **всегда False**
  (ошибка конфигурации не должна открыть дверь). Сравнение через `secrets.compare_digest` — за постоянное время (нельзя подобрать токен по времени ответа).

### 1.6. `app/models.py` — таблицы
- Статусы: `CREATING`, `PROCESSING`, `SUCCEEDED`, `FAILED`, `REFUNDED`; `ACTIVE_STATUSES = (creating, processing)`.
- `Payment` (`payments`):
  - `id` — наш UUID; **его же** передаём в booking-service как `payment_id` (повторный confirm тем же id идемпотентен).
  - `booking_id` — бронь (= `order_id` у платёжки).
  - `external_payment_id` — id у платёжки, `unique=True`, NULL пока `creating`.
  - `status`, `counted` (деньги засчитаны за бронь), `needs_refund` (надо вернуть), `booking_marked_refunded` (booking уведомлён о возврате).
  - `created_at`, `updated_at` — `DateTime(timezone=True)` + `server_default=func.now()`; `updated_at` ещё и `onupdate=func.now()`.
  - Ограничения (`__table_args__`):
    - `ck_payments_status` — только 5 статусов.
    - `ck_payments_counted_succeeded` — `NOT counted OR status = 'succeeded'`.
    - `ck_payments_counted_xor_refund` — `NOT (counted AND needs_refund)`.
    - `uq_payments_active_per_booking` — `UNIQUE (booking_id) WHERE status IN ('creating','processing')` — **правило 4**.
    - `uq_payments_counted_per_booking` — `UNIQUE (booking_id) WHERE counted` — **правило 7**.
    - `ix_payments_booking_id`, `ix_payments_status_updated_at` — для поиска и для сверки.
- `WebhookLog` (`webhook_log`): `received_at`, `remote_addr`, `headers` (JSONB, **без токена**), `body` (сырой текст), `token_ok`, `response_status`, `result`, `processed_at`.
- `OutgoingLog` (`outgoing_log`): `target` (`gateway`/`booking`, CHECK), `method`, `url`, `request_body`, `response_status`, `response_body`, `error`, `duration_ms`, `started_at`, `finished_at`.

### 1.7. `app/outlog.py` — запись логов
Каждая запись лога — **своя короткая транзакция** (переживает откат бизнес-транзакции), ограничена `LOG_WRITE_TIMEOUT = 3` с.
Ошибка записи лога пишется в stderr, но **никогда не ломает запрос** (`except Exception`).
- `to_text(value)` — превращает тело в строку (bytes → utf-8, dict → JSON), обрезает до `MAX_BODY = 10_000`.
- `outgoing_start(...)` — INSERT строки исходящего запроса **до** запроса, возвращает её id (или `None`, если не получилось).
- `outgoing_finish(...)` — UPDATE этой строки: код, ответ, ошибка, длительность, `finished_at = now()`.
- `webhook_received(sm, headers, body, remote_addr)` — INSERT входящего webhook; заголовки из `HIDDEN_HEADERS`
  (`x-team-token`, `authorization`, `cookie`, `proxy-authorization`) **выбрасываются**.
- `webhook_finished(sm, row_id, token_ok, status, result)` — дописывает итог: токен ок?, код ответа, результат, `processed_at`.
- `BatchLogWriter` — очередь (до 20 000) + фоновая задача, которая пишет готовые строки пачками до 500 одним INSERT.
  `put()` кладёт строку, `flush()` ждёт, пока очередь опустеет (≤ 5 с), `aclose()` = flush + остановка задачи. Переполнение → строка теряется (`dropped += 1`).
- `outgoing_row(...)` — собирает словарь строки для `BatchLogWriter`.

### 1.8. `app/http.py` — базовый HTTP-клиент
- `UpstreamUnavailable` — исключение «ответа, которому можно верить, нет»: таймаут, обрыв, 5xx. Реальное состояние **неизвестно**.
- `LoggedClient`:
  - `__init__` — `httpx.AsyncClient` с заголовком `X-Team-Token`, `httpx.Timeout(timeout)` на каждую фазу, лимиты соединений;
    `total_timeout = timeout * 2` — общий потолок на весь запрос.
  - `log_before_request` — `True` у платёжки (строка лога до запроса и дописывается после → видно даже запрос, во время которого
    сервис упал); `False` у booking-клиента (одна полная строка после вызова, через `BatchLogWriter`). В коммите `16` оба клиента писали «до и после».
  - `request(method, path, json, params)` — пишет лог, выполняет запрос под `asyncio.timeout(self.total_timeout)`; ошибка сети/таймаут → лог с `error`
    и `UpstreamUnavailable`; код ≥ 500 → `UpstreamUnavailable`; код < 500 → возвращает ответ (решать, что значит 4xx, — дело вызывающего).
  - `aclose()` — дождаться логов, закрыть клиент.
- `json_or_none(resp)` — JSON ответа или `None`, если это не JSON.

### 1.9. `app/gateway.py` — клиент внешней платёжки
- `normalize_status(value)` — слова платёжки → `succeeded` / `failed` / `refunded` / `pending`. Неизвестное слово → `pending` (не финал).
- `extract_payment_id(data)` — id из `payment_id` / `id` / `external_payment_id`.
- `ExternalPayment` — `id`, `status`, `order_id`.
- `GatewayRejected` — платёжка **поняла и отказала** (4xx): платежа точно нет.
- `_parse_payment(data)` — разбирает объект (в т.ч. обёрнутый в `"payment"`); без id → `None`.
- `GatewayClient.create_payment(order_id)` — `POST /payments {"order_id", "amount"}`.
  408/409/425/429 → `UpstreamUnavailable` (исход неизвестен); другие 4xx → `GatewayRejected`; 2xx без id → `UpstreamUnavailable`.
- `GatewayClient.list_payments(order_id)` — `GET /payments?order_id=`. **Любой** непонятный ответ (4xx, не список, элемент без id) →
  `UpstreamUnavailable`. Причина: ложное «платежей нет» привело бы ко второму списанию. Принимает список, обёртку `payments/items/results/data` или один объект.
  Отбрасывает элементы с чужим `order_id`.
- `GatewayClient.refund(external_payment_id)` — `POST /refunds {"payment_id"}`. 2xx → ок; 409 с текстом «refund» → «уже возвращён» = тоже ок;
  всё остальное → `UpstreamUnavailable` (деньги, возможно, ещё у нас — `needs_refund` остаётся, сверка повторит).

### 1.10. `app/booking_client.py` — клиент booking-service (контракт 4.3)
- `BookingClient.get_booking(id)` — `GET /internal/bookings/{id}`: 404 → `None`; 200 с полем `status` → dict; иначе → `UpstreamUnavailable`.
- `BookingClient.confirm(id, payment_id)` — `POST /internal/bookings/{id}/confirm {"payment_id"}`: 404 → `"not_found"`;
  200 + `result` ∈ {`paid`, `refund_required`} → это значение; иначе (в т.ч. 401) → `UpstreamUnavailable`.
- `BookingClient.mark_refunded(id, payment_id)` — 404 → `"not_found"`, 200 → `"ok"`, иначе `UpstreamUnavailable`.
- `public_booking(data)` — бронь строго в формате ТЗ `{id, seat_id, status, expires_at}`.

### 1.11. `app/services.py`
- `Services` — всё, что нужно обработчикам и сверке, создаётся **один раз** на процесс: настройки, два движка БД, две фабрики сессий, клиенты платёжки и booking.
- `Services.build(...)` — собирает это; `gateway_transport`/`booking_transport` позволяют тестам подставить заглушки.
- `aclose()` — закрыть клиенты, дождаться логов, закрыть пулы.

### 1.12. `app/main.py`
- `create_app(settings, gateway_transport, booking_transport)` — создаёт FastAPI.
  - `lifespan` — при старте `Services.build`, запуск фоновой сверки `reconciler.run_forever` (если `reconcile_enabled`);
    при остановке `stop.set()`, ждёт задачу до 15 с, потом закрывает ресурсы.
  - Подключает роутеры `pay`, `webhooks`, `internal`.
  - `GET /health` — `SELECT 1` в базе; всегда 200, в теле `db: ok/error` и версия.
- `app = create_app()` — объект для uvicorn.

### 1.13. `app/routes/pay.py` — `POST /bookings/{id}/pay`
- `_is_payable(booking)` — `status == "held"` и (`expires_at` нет или `expires_at > utcnow()`).
  Это **предварительная** проверка; окончательное решение «успела ли бронь» принимает booking-service в `confirm` по времени своей БД.
- `pay(booking_id, request)` — подробно в разделе 2.1.

### 1.14. `app/payflow.py` — внешняя часть `/pay`
- `known_external_ids(svc, ids)` — какие из этих внешних id уже записаны у нас.
- `pick_unlinked(svc, items)` — из платежей заказа у платёжки выбрать тот, который **ни одна наша строка ещё не знает**
  (кроме `failed`/`refunded`); `succeeded` — первым.
- `attach_external(svc, payment_id, external_id)` — под `FOR UPDATE`: если строка уже привязана к этому id → True (webhook успел раньше);
  если привязана к другому или уже не `creating` → False; иначе записать id и `creating → processing`. `IntegrityError` (этот внешний id уже у другой строки) → False.
  **Никогда не двигает платёж назад.**
- `mark_failed_if_creating(svc, payment_id)` — под `FOR UPDATE`: `creating` без внешнего id → `failed`.
- `start_external_payment(svc, payment_id, booking_id)` — `POST /payments` **ровно один раз**:
  - `GatewayRejected` → `mark_failed_if_creating` → `"rejected"`.
  - `UpstreamUnavailable` → `list_payments` (недоступен → `"unknown"`) → `pick_unlinked` (нет → `"unknown"`, строка остаётся `creating`).
  - Нашли внешний платёж → `attach_external`. Не удалось привязать → `record_unlinked_external` (запомнить, чтобы деньги не потерялись) и,
    если он `succeeded`, сразу `handle_gateway_result` → `"unknown"`.
  - Привязали и статус уже не `pending` → `handle_gateway_result` → `"linked"`.

### 1.15. `app/processing.py` — сердце сервиса
- `is_final(p)` — делать больше нечего: `failed`; или `succeeded` + `counted`; или `refunded` + `booking_marked_refunded`.
- `_lock(s, svc, payment_id)` — `lock_timeout` + `s.get(Payment, id, with_for_update=True, populate_existing=True)` = `SELECT … FOR UPDATE`
  и свежие данные из базы (а не из кеша сессии).
- `_resolve_payment(svc, booking_id, external_id, gw_status)` — найти нашу строку:
  1. по `external_payment_id` (обычный SELECT);
  2. иначе в транзакции `SELECT … FOR UPDATE` активного платежа брони: если у него ещё нет внешнего id — **привязать** этот id и поставить `processing`
     (это случай «webhook пришёл раньше, чем `/pay` сохранил id»);
  3. если в webhook нет id — последний платёж брони (финальный так и останется);
  4. иначе это неизвестный внешний платёж → `record_unlinked_external`.
- `record_unlinked_external(...)` — вставить строку для чужого/дубля: `succeeded` → статус `succeeded` (дальше confirm → возврат), иначе `failed`
  с внешним id (чтобы поздний `succeeded` по нему не потерялся). Параллельный дубль уже вставил → `IntegrityError` → вернуть его id.
- `_confirm(svc, s, p)` — вызвать `booking.confirm(booking_id, p.id)` **с удерживаемой блокировкой строки**:
  - `UpstreamUnavailable` → `"confirm_deferred"`, ничего не меняем;
  - `paid` и у брони нет другого засчитанного платежа → `succeeded`, `counted=True` → `"paid"`;
  - иначе (`refund_required`, `not_found`, или уже засчитан другой) → `succeeded`, `needs_refund=True` → `"refund_required"`, продолжить.
- `_find_external_for_refund(svc, p)` — если у `succeeded` строки нет внешнего id: найти у платёжки непривязанный `succeeded`.
- `_refund(svc, p)` — `gateway.refund(external_id)`; ошибка → `"refund_deferred"` (`needs_refund` остаётся); успех → `status = refunded`, продолжить.
- `_mark_refunded(svc, p)` — `booking.mark_refunded`; `ok`/`not_found` → `booking_marked_refunded = True` → `"refund_done"`; недоступен → `"mark_refunded_deferred"`.
- `_step(svc, payment_id, gw_status, named_external_id)` — **одна транзакция** (`async with svc.sm() as s, s.begin()`), по порядку:
  1. `_lock` (FOR UPDATE); нет строки → `"payment_not_found"`.
  2. `failed` + пришёл `succeeded` + платёжка назвала **именно этот** внешний id → вернуть в `succeeded` и `_confirm` (D-P13: деньги списаны — их надо засчитать или вернуть).
  3. `is_final(p)` → `"already_final"` (**правило 5**).
  4. Активный (`creating/processing`): `failed`/`refunded` → `failed` (бронь не трогаем); не `succeeded` → `"pending"`; `succeeded` → `_confirm`.
  5. `succeeded` без `counted` и без `needs_refund` → `_confirm`; `succeeded` + `needs_refund` → `_refund`; `refunded` без отметки → `_mark_refunded`.
  Выход из `s.begin()` = **COMMIT** — до того, как вызывающий кому-то ответит.
- `advance(...)` — повторяет `_step` до `MAX_STEPS = 5` раз, пока шаг говорит «продолжай». Ошибка БД (`lock_timeout`, deadlock, пул) → `"busy"` (сверка доделает).
- `handle_gateway_result(svc, booking_id, external_payment_id, status)` — **общая функция**: `_resolve_payment` → `advance`. Ошибка БД → `"busy"`, строки нет → `"unknown_payment"`.

### 1.16. `app/routes/webhooks.py` — `POST /webhooks/payment`
- `payment_webhook(request)` — подробно в разделе 2.2.
- Внутренняя `answer(code, result, authorized)` — дописывает итог в `webhook_log` (`webhook_finished`) и возвращает JSON `{"status": "ok"|"error", "result"}`.

### 1.17. `app/routes/internal.py` — `POST /internal/reset`
- Без верного токена → 401. До 3 попыток: `SET LOCAL lock_timeout = 5000` + `TRUNCATE payments, webhook_log, outgoing_log RESTART IDENTITY` → 200 `{"status":"ok"}`.
  Не удалось взять блокировку 3 раза (`DBAPIError`) → 409 `{"detail": "busy, retry"}`. Наружу через прокси не открыт.

### 1.18. `app/reconciler.py` — фоновая сверка
- Константы: `ADVISORY_KEY = 727002`, `BATCH = 200`, `WATCH_FAILED_SECONDS = 900`, `CYCLE_LIMIT_SECONDS = 60`, `GATEWAY_FAILS_PER_CYCLE = 3`.
- `_touch(svc, id)` — `updated_at = now()`: посещённая строка уходит в конец очереди, «вечные» строки не блокируют новые (D-P20).
- `_older_than(column, seconds)` — условие `column <= now() - make_interval(secs => :age)` — **время базы**, не Python.
- `_stale_active(svc)` — `creating/processing`, у которых `updated_at` старше `reconcile_after_seconds`, по возрастанию `updated_at`, ≤ 200.
- `_creating_too_long(svc, id)` — эта строка всё ещё `creating` и `created_at` старше `creating_fail_after_seconds` (30 с).
- `_unfinished(svc)` — `succeeded` без `counted` или `refunded` без `booking_marked_refunded`, старше N секунд.
- `_watched_failed_bookings(svc)` — брони с `failed` платежами **с внешним id**, созданными за последние 15 минут (ловим поздний успех).
- `_apply_all_items(svc, booking_id, items, stats)` — каждый внешний платёж заказа: неизвестный `succeeded` → `handle_gateway_result`;
  неизвестный другой → `record_unlinked_external`; известный `succeeded` → `handle_gateway_result` (для финального это no-op, «ошибочно failed» оживит).
- `_reconcile_active(svc, p, stats)` — для одной зависшей строки: спросить `list_payments`;
  - есть внешний id и платёжка дала не `pending` → `handle_gateway_result`;
  - нет внешнего id (упали между INSERT и сохранением id): `pick_unlinked` → `pending` → `attach_external`; финальный → `handle_gateway_result`;
    ничего нет и `_creating_too_long` → `mark_failed_if_creating` (пользователь может платить снова);
  - затем ещё раз `list_payments` и `_apply_all_items` (дубли и поздние успехи).
- `_gateway_down(stats)` — платёжка 3 раза недоступна в этом проходе → прекратить к ней обращаться до следующего.
- `reconcile_once(svc)` — три цикла: зависшие активные → наблюдаемые `failed` → незаконченные (`advance(svc, pid, "succeeded")`). Ошибки ловятся по одной строке.
- `reconcile_cycle(svc)` — `pg_try_advisory_lock(727002)` на отдельном соединении: не получили → `None` (сверяет другой воркер); проход ограничен 60 с; в `finally` — unlock.
- `run_forever(svc, stop)` — цикл: проход, лог статистики, пауза `reconcile_interval_seconds` или до сигнала остановки.

### 1.19. Тесты (`tests/`) — что в них важно
- `conftest.py` — схема строится **настоящей миграцией** Alembic; перед каждым тестом `TRUNCATE`; приложение с заглушками; сверка выключена (`reconcile_enabled=False`).
- `fake_gateway.py` — заглушка платёжки: `fail_create` (`timeout_before`, `timeout_after`, `500`, `400`), `list_down`, `refund_down`, `create_delay`, счётчики `create_calls`, `refund_calls`.
- `mock_booking.py` — заглушка booking-service строго по контракту 4.3 (таблица confirm, mark-refunded, ленивое истечение, `asyncio.Lock` вместо FOR UPDATE), `down`, `confirm_delay`.
- `helpers.py` — чтение таблиц; `flush_logs` — дождаться пачки логов.
- `test_pay.py`, `test_webhook.py`, `test_processing.py`, `test_reconciler.py`, `test_schema.py`, `test_gateway_client.py`, `test_booking_client.py`, `test_internal_reset.py`, `test_health.py`.
- `test_crash.py` — **настоящий** `SIGKILL` процесса uvicorn посреди `/pay`, перезапуск, проверка, что сверка всё довела без второго списания.
- `test_live_booking.py` — против настоящего booking-service (пропускается без `LIVE_BOOKING_URL` и `TEAM_TOKEN`).

---

## 2. Полный путь запроса

### 2.1. Обычный путь: `/pay` → webhook `succeeded` → `paid`

```
Клиент ── POST /bookings/{id}/pay ──► app/routes/pay.py:pay
  1. uuid.UUID(booking_id)                       не UUID → 404 "booking not found"
  2. deadline = now + PAY_BUDGET_SECONDS (25 с); всё до шага 4 внутри asyncio.timeout_at(deadline)
  3. svc.booking.get_booking(bid)                app/booking_client.py:BookingClient.get_booking
        → GET /internal/bookings/{id} + X-Team-Token (через app/http.py:LoggedClient.request, лог в outgoing_log)
        UpstreamUnavailable → 409 "booking service unavailable, retry later"
        None                → 404
        not _is_payable()   → 409 {"detail": "booking is not held", "booking": {...}}
  4. INSERT payments(id=новый uuid, booking_id, status='creating')  + COMMIT        ◄── «замок» на бронь
        IntegrityError (uq_payments_active_per_booking) → 202 + бронь, БЕЗ нового списания
        другая SQLAlchemyError                          → 409 "payment service busy, retry later"
        TimeoutError (бюджет кончился до INSERT)        → 409 "payment service busy, retry later"
  5. budget = min(12 с, остаток до deadline); asyncio.timeout(budget):
        app/payflow.py:start_external_payment
          → app/gateway.py:GatewayClient.create_payment → POST {PAYMENT_URL}/payments {"order_id", "amount": 100}
             (outgoing_log: строка ДО запроса, дописывается ПОСЛЕ)
          → app/payflow.py:attach_external  (FOR UPDATE; creating → processing; external_payment_id; COMMIT)
          → статус 'pending' → "linked"
        любое исключение здесь → только log.exception, строка остаётся для сверки
  6. 202 + public_booking(booking)  (бронь, прочитанная на шаге 3 — статус "held")

Платёжка ── POST /webhooks/payment {"payment_id","order_id","status":"succeeded"} ──► app/routes/webhooks.py:payment_webhook
  1. raw = await request.body()
  2. outlog.webhook_received(svc.log_sm, ...)    ◄── ПЕРВЫМ ДЕЛОМ, своя транзакция, без токена в заголовках
  3. token_ok(...) неверный → answer(401, "invalid token", authorized=False)
  4. json.loads; не JSON → 400; не объект → 400
  5. external_id = extract_payment_id; status = normalize_status; order = order_id
        нет order_id, но есть id → booking_id из нашей строки по external_payment_id (ошибка БД → 200 "error_deferred")
        всё ещё нет → 400 "order_id required"; не UUID → 404 "unknown order"
  6. asyncio.timeout(WEBHOOK_BUDGET_SECONDS = 22 с):
        svc.booking.get_booking → None → 404 "unknown order"; booking недоступен → пропускаем проверку
        status == 'pending' → 200 "ignored: not a final status"
        app/processing.py:handle_gateway_result
           → _resolve_payment: строка по external_payment_id
           → advance → _step (транзакция):
                _lock: SELECT … FOR UPDATE
                активный + succeeded → _confirm → POST /internal/bookings/{id}/confirm {"payment_id": <наш payments.id>}
                     booking-service: FOR UPDATE брони, held и не истекла → paid, место sold → {"result":"paid"}
                другого counted нет → status='succeeded', counted=true
                выход из s.begin() → COMMIT
           → "paid"
  7. TimeoutError → "timeout_deferred"; любое другое исключение → "error_deferred" (никогда не 5xx)
  8. answer(200, result) → outlog.webhook_finished → 200 {"status":"ok","result":"paid"}
```
Тесты: `test_pay.py::test_happy_path_202_and_payment_processing`, `test_webhook.py::test_succeeded_webhook_sells_seat`,
`test_processing.py::test_succeeded_confirms_booking`.

### 2.2. Webhook пришёл раньше, чем `/pay` получил ответ на `POST /payments`

```
/pay:     INSERT creating + COMMIT ──► POST /payments ............(платёжка медленная)............ ответ ──► attach_external
                                          │
платёжка:                                 └─► webhook succeeded (payment_id=ext-1)
webhook:  лог → токен → get_booking → handle_gateway_result
          _resolve_payment: по external_payment_id ничего нет
                            → SELECT активной строки брони FOR UPDATE: она creating и external_payment_id IS NULL
                            → записать ext-1, status=processing, COMMIT
          advance → _step → _confirm → paid → counted=true, COMMIT → 200 "paid"
/pay:     attach_external(…, ext-1): FOR UPDATE, p.external_payment_id == ext-1 → True («webhook был быстрее»)
          ответ POST /payments имел статус pending → дальше ничего; (если не pending → handle_gateway_result → "already_final")
          → 202
```
Если они пересекаются по времени, `attach_external` и `_resolve_payment` берут `FOR UPDATE` одной и той же строки — выполняются по очереди,
и никто не двигает платёж назад (`attach_external` возвращает False, если строка уже не `creating`).
Тест: `test_webhook.py::test_webhook_before_pay_answer`, `test_processing.py::test_result_before_external_id_saved`.

### 2.3. Дубли webhook (последовательные и одновременные)

```
webhook #1 ─► лог#1 ─► токен ─► _step: FOR UPDATE (взял) ─► confirm ─► counted=true ─► COMMIT (снял) ─► 200 "paid"
webhook #2 ─► лог#2 ─► токен ─► _step: FOR UPDATE (ждёт #1) ................................► получил строку
                                      populate_existing=True → видит counted=true → is_final → 200 "already_final"
webhook #3 (status=failed после paid) ─► is_final → "already_final" (статус не меняется)
```
- Каждый дубль **записан** в `webhook_log` (23 строки в `test_repeated_webhook_changes_nothing`, 100 строк в `test_100_duplicates_during_slow_confirm_are_all_logged`).
- `confirm` у booking-service вызывается ровно 1 раз (`test_processing.py::test_parallel_duplicates_confirm_once`, `test_webhook.py::test_repeated_webhook_changes_nothing`).
- Неизвестный внешний id → `record_unlinked_external`; второй такой же дубль упирается в `UNIQUE(external_payment_id)` → `IntegrityError` → берёт уже вставленную строку.
- Ожидание блокировки ограничено `lock_timeout` 15 с → при превышении `advance` вернёт `"busy"`, ответ всё равно 200, доделает сверка.

### 2.4. Поздний webhook: `succeeded` после истечения брони → возврат

```
webhook succeeded ─► _step #1 (транзакция 1): FOR UPDATE; активный + succeeded → _confirm
                       booking-service: бронь истекла → expired, место free → {"result":"refund_required"}
                       → status=succeeded, needs_refund=true, counted=false; COMMIT          ◄── намерение сохранено ДО возврата
                  ─► _step #2 (транзакция 2): FOR UPDATE; succeeded + needs_refund → _refund
                       POST {PAYMENT_URL}/refunds {"payment_id": ext}  → 2xx (или 409 «already refunded»)
                       → status=refunded; COMMIT
                  ─► _step #3 (транзакция 3): FOR UPDATE; refunded, не отмечен → _mark_refunded
                       POST /internal/bookings/{id}/mark-refunded → бронь не paid → refunded
                       → booking_marked_refunded=true; COMMIT → "refund_done"
─► 200 {"result":"refund_done"}
```
- Возврат не удался (`refund_down`) → `"refund_deferred"`, строка `succeeded + needs_refund` → сверка (`_unfinished` → `advance`) повторит.
- `mark-refunded` не дошёл → `"mark_refunded_deferred"`, строка `refunded` без отметки → сверка повторит.
- После этого дубль → `already_final`, второго возврата нет (`gateway.refund_calls == [ext]`).
- То же для «бронь уже оплачена другим платежом» и для дубля платёжки: `confirm` → `refund_required` → возврат, бронь `paid` не трогается.
Тесты: `test_webhook.py::test_webhook_after_expiry_refunds`, `test_processing.py::test_succeeded_after_expiry_is_refunded`,
`test_processing.py::test_refund_down_keeps_needs_refund_then_finishes`, `test_reconciler.py::test_interrupted_refund_is_retried`,
`test_reconciler.py::test_interrupted_mark_refunded_is_retried`, `test_processing.py::test_unknown_succeeded_payment_for_paid_booking_is_refunded`.

Другой вид «позднего» webhook — `succeeded` после того, как мы пометили платёж `failed` (например, сверка решила, что `creating` не создан):
`_step` п.2 вернёт его в `succeeded` и пропустит через `_confirm` — **только если** платёжка назвала именно этот внешний id.
Webhook без `payment_id` такой платёж **не оживляет**. Тесты: `test_processing.py::test_failed_then_late_success_is_handled`,
`test_reconciler.py::test_webhook_without_payment_id_does_not_revive_failed`.

### 2.5. Потерянный webhook → сверка

```
/pay → processing (ext-1) ... платёжка списала деньги, но webhook так и не пришёл
каждые 5 с: app/reconciler.py:run_forever → reconcile_cycle (pg_try_advisory_lock 727002) → reconcile_once
   _stale_active: processing и updated_at <= now() - 10 с
   _reconcile_active: gateway.list_payments(order_id) → ext-1 'succeeded' (не pending)
        → handle_gateway_result(…, ext-1, 'succeeded')   ◄── та же функция, что у webhook
        → _step → _confirm → paid → counted=true → COMMIT
   _touch(p.id)
следующий проход: всё финально → пустая статистика
```
- `failed` по той же схеме → `failed`, бронь `held`.
- Платёжка держит `pending` → ничего не меняется, строка уходит в конец очереди (`_touch`).
- Платёжка недоступна → ничего не меняется (`stats["gateway_unavailable"]`), после 3 таких — проход больше к ней не ходит.
Тесты: `test_reconciler.py::test_lost_webhook_is_applied`, `::test_lost_failed_webhook`, `::test_pending_payment_is_left_alone`,
`::test_gateway_down_changes_nothing`, `::test_gateway_down_stops_the_pass_early`, `::test_background_task_runs`.

### 2.6. Потерянный ответ на `POST /payments` (без падения)

```
POST /payments → платёжка СОЗДАЛА платёж, но ответ потерян (timeout) → UpstreamUnavailable
   → GET /payments?order_id= → нашли непривязанный → attach_external → processing   (test_lost_answer_is_found_by_get_not_by_second_post)
   → GET ничего не показал → "unknown", строка creating, ВТОРОГО POST НЕТ           (test_request_not_delivered_is_never_posted_twice)
        повторный /pay → IntegrityError → 202 без списания
        сверка: платёж появился → привязать; не появился 30 с → failed → можно платить снова
   → GET тоже недоступен → "unknown", строка creating                                (test_gateway_down_leaves_creating_and_no_5xx)
POST /payments → 4xx (кроме 408/409/425/429) → GatewayRejected → failed сразу        (test_gateway_rejects_payment_marks_failed_and_pay_again_works)
```

### 2.7. SIGKILL посреди `/pay` → перезапуск → сверка

Где может умереть процесс и что останется в базе:

| Момент убийства | Что в базе | Что делает сверка после перезапуска |
|---|---|---|
| до COMMIT `creating` | ничего | нечего делать; клиент получил обрыв, может повторить `/pay` |
| после COMMIT `creating`, до/во время `POST /payments` (платёжка не создала) | `creating`, `external_payment_id = NULL` | `_reconcile_active` → `list_payments` пусто → ждёт, пока `created_at` старше 30 с (`_creating_too_long`) → `mark_failed_if_creating` → `failed`; `/pay` снова работает |
| платёжка создала платёж, мы не сохранили id | `creating`, id NULL | `pick_unlinked` находит его → `pending`: `attach_external` (→ `processing`); `succeeded`/`failed`: `handle_gateway_result` → `_resolve_payment` привязывает к активной строке → confirm/failed |
| во время `confirm` (транзакция с FOR UPDATE не закоммичена) | Postgres откатывает транзакцию: строка `processing` | сверка снова видит `processing` → `succeeded` у платёжки → `confirm` **тем же** `payment_id` → booking отвечает `paid` (идемпотентно) |
| после COMMIT `needs_refund=true`, до/во время `POST /refunds` | `succeeded + needs_refund` | `_unfinished` → `advance` → `_refund`; если возврат уже прошёл — платёжка отвечает 409 «already refunded» → считаем успехом |
| после COMMIT `refunded`, до `mark-refunded` | `refunded`, `booking_marked_refunded=false` | `_unfinished` → `_mark_refunded` |

```
test_crash.py: 6 броней × 3 параллельных /pay, платёжка отвечает через 3 с
   ждём 6 строк 'creating' → SIGKILL → клиенты получают обрыв
   платёжка доделывает 6 созданий (webhook не шлёт) → всем ставим succeeded
   перезапуск uvicorn (RECONCILE_AFTER_SECONDS=1, INTERVAL=0.5)
   сверка: creating без id → pick_unlinked → succeeded → handle_gateway_result → привязка → confirm → paid
   проверки: у каждой брони ровно 1 counted, бронь paid, gw.create_calls == 6 (второго POST нет), refund_calls == []
```
Тесты: `test_crash.py::test_sigkill_during_pay_then_reconciler_finishes_without_second_charge`,
`test_reconciler.py::test_crash_after_gateway_created_payment`, `::test_crash_after_gateway_succeeded`,
`::test_crash_before_gateway_call_marks_failed_and_pay_again`.

### 2.8. `failed` → оплатить снова

```
webhook failed ─► _step: активный + failed → status='failed' (бронь НЕ трогаем, confirm не вызывается) → 200 "failed"
повторный /pay ─► get_booking: held → INSERT creating
                  индекс uq_payments_active_per_booking смотрит только creating/processing → 'failed' не мешает → COMMIT
               ─► POST /payments → processing → 202
webhook succeeded по НОВОМУ ext ─► paid
в базе: ['failed', 'succeeded'(counted)]
```
Тесты: `test_webhook.py::test_failed_then_pay_again`, `test_processing.py::test_failed_keeps_booking_held`,
`test_schema.py::test_only_one_active_payment_per_booking` (после `failed` вставка снова проходит).

### 2.9. Ошибки соседей → никогда не 5xx

| Что сломалось | `/pay` | webhook | сверка |
|---|---|---|---|
| booking-service недоступен | 409 (ничего не вставлено) | проверка 404 пропускается; `confirm` → `confirm_deferred`, 200 | повторит confirm |
| платёжка 5xx/таймаут | 202, строка `creating` | — | ничего не меняет, повторит |
| БД не даёт вставить | 409 «busy» | `busy` / `error_deferred`, 200 | повторит |
| бюджет времени кончился | 409 до INSERT; после INSERT — 202 | `timeout_deferred`, 200 | доделает |

Тесты: `test_pay.py::test_booking_service_down_is_not_5xx`, `::test_pay_never_longer_than_30s`, `::test_whole_pay_request_has_one_deadline`,
`test_webhook.py::test_booking_down_webhook_is_200_and_deferred`, `::test_bad_body_is_400_not_500`.

---

## 3. «Удалят эту строку — какое правило сломается и какой тест упадёт»

Колонка «тест упадёт» — результат реального прогона с внесённой поломкой (кроме `test_crash.py`, он в прогоны не входил).

| # | Где / что удалили (или испортили) | Какое правило ломается | Какой тест упадёт (проверено) |
|---|---|---|---|
| 1 | `migrations/versions/0001_initial.py`: весь `op.create_index("uq_payments_active_per_booking", ...)` | Правило 4: параллельные `/pay` вставят несколько `creating` → несколько `POST /payments` | `test_pay.py::test_100_parallel_pay_create_one_payment`, `::test_repeated_pay_while_processing_does_not_charge`, `::test_request_not_delivered_is_never_posted_twice`, `test_schema.py::test_migration_matches_models`, `::test_only_one_active_payment_per_booking` |
| 2 | там же: `postgresql_where=sa.text("status IN ('creating','processing')")` (индекс стал полным UNIQUE) | ТЗ 6.2: после `failed` нельзя оплатить снова; дубли платёжки нельзя записать | `test_webhook.py::test_failed_then_pay_again`, `test_pay.py::test_gateway_rejects_payment_marks_failed_and_pay_again_works`, `test_reconciler.py::test_crash_before_gateway_call_marks_failed_and_pay_again`, `::test_duplicate_external_charge_is_refunded`, `::test_lost_late_success_of_unlinked_duplicate_is_refunded`, `test_processing.py::test_unknown_succeeded_payment_for_paid_booking_is_refunded`, `test_schema.py` (2 теста) |
| 3 | **только** `app/models.py`: `Index("uq_payments_active_per_booking", ..., postgresql_where=text("status IN ('creating','processing')"))` | На работу **не влияет**: схему строит миграция, а не модели. Модель и миграция просто расходятся | **Ни один** тест не падает (`test_schema.py` смотрит реальную базу, созданную миграцией) |
| 4 | миграция: `op.create_index("uq_payments_counted_per_booking", ..., postgresql_where=sa.text("counted"))` | Правило 7: пропадает защита базы от двух засчитанных платежей одной брони | `test_schema.py::test_migration_matches_models`, `::test_only_one_counted_payment_per_booking` |
| 5 | миграция: `sa.UniqueConstraint("external_payment_id", name="payments_external_payment_id_key")` | Правило 5/7: дубль webhook про неизвестный платёж может создать две строки | `test_schema.py::test_migration_matches_models`, `::test_external_payment_id_unique` |
| 6 | миграция: `sa.CheckConstraint("NOT counted OR status = 'succeeded'", ...)` | Правило 7: засчитанным может оказаться не-`succeeded` платёж | `test_schema.py::test_status_check_and_counted_only_for_succeeded` |
| 7 | `app/processing.py:_lock`: `with_for_update=True` | Правило 5: одновременные дубли webhook обрабатываются параллельно, confirm вызывается несколько раз | `test_processing.py::test_parallel_duplicates_confirm_once` |
| 8 | `app/processing.py:_resolve_payment`: `.with_for_update()` в выборке активного платежа | Гонка «webhook раньше ответа» / два webhook раньше ответа — привязка без блокировки | **Ни один** тест не падает (честно: эту гонку тесты не ловят; спасает `_lock` в `_step` и `UNIQUE(external_payment_id)`) |
| 9 | `app/processing.py:_step`: `if is_final(p): return "already_final", False` | Правило 5: повтор меняет состояние (повторный confirm, `failed` после `paid`…) | `test_processing.py::test_duplicate_result_changes_nothing`, `::test_parallel_duplicates_confirm_once`, `::test_succeeded_after_expiry_is_refunded`, `::test_unknown_failed_payment_is_recorded_as_failed`, `test_reconciler.py::test_webhook_without_payment_id_does_not_revive_failed` |
| 10 | `app/processing.py:is_final`: строка `or (p.status == SUCCEEDED and p.counted)` | Правило 5: оплаченный платёж не считается финальным, дубль снова идёт в confirm | `test_processing.py::test_duplicate_result_changes_nothing`, `::test_parallel_duplicates_confirm_once` |
| 11 | `app/processing.py:is_final`: `p.status == FAILED` | Правило 5: дубль после `failed` снова что-то делает | `test_processing.py::test_unknown_failed_payment_is_recorded_as_failed`, `test_reconciler.py::test_webhook_without_payment_id_does_not_revive_failed` |
| 12 | `app/processing.py:_confirm`: `if result == PAID:` → `!=` (перевёрнутая проверка) | Правило 7: оплаченные брони получают возврат, а истёкшие засчитываются | падает ~24 теста, напр. `test_processing.py::test_succeeded_confirms_booking`, `test_webhook.py::test_succeeded_webhook_sells_seat`, `::test_webhook_after_expiry_refunds`, `test_reconciler.py::test_lost_webhook_is_applied` |
| 13 | `app/processing.py:_step`: `if gw_status in (GW_FAILED, GW_REFUNDED):` → `(GW_SUCCEEDED, ...)` | ТЗ 6.3 п.5: `succeeded` превращается в `failed` | ~20 тестов, напр. `test_processing.py::test_failed_keeps_booking_held`, `test_webhook.py::test_succeeded_webhook_sells_seat`, `test_reconciler.py::test_lost_failed_webhook` |
| 14 | `app/processing.py:_step`: условие `p.status == FAILED and gw_status == GW_SUCCEEDED ...` (блок D-P13) | Правило 7: деньги поздно списанного платежа «теряются» (не засчитаны и не возвращены) | `test_processing.py::test_failed_then_late_success_is_handled`, `test_reconciler.py::test_lost_late_success_of_unlinked_duplicate_is_refunded` |
| 15 | `app/processing.py:_step`: `and p.external_payment_id == named_external_id` | Правило 5: webhook без `payment_id` оживляет `failed` и продаёт место | `test_reconciler.py::test_webhook_without_payment_id_does_not_revive_failed` |
| 16 | `app/processing.py:_confirm`: проверка `other_counted` (`if other_counted is None:` → всегда True) | Правило 7, защита «на всякий случай» | **Ни один** тест: mock booking-service сам отвечает `refund_required` чужому платежу, а индекс `uq_payments_counted_per_booking` всё равно не дал бы закоммитить второй `counted` (`advance` вернул бы `busy`) |
| 17 | `app/routes/webhooks.py`: вызов `outlog.webhook_received(...)` (лог убран) | ТЗ 6.3 п.1 / 6.6: «все webhook есть в логах», «сначала лог» | `test_webhook.py::test_without_token_401_and_logged_first`, `::test_succeeded_webhook_sells_seat`, `::test_repeated_webhook_changes_nothing`, `::test_bad_body_is_400_not_500`, `::test_100_duplicates_during_slow_confirm_are_all_logged` |
| 18 | `app/routes/webhooks.py`: `if not token_ok(...): return await answer(401, ...)` | ТЗ 6.3 п.2: webhook без токена меняет деньги | `test_webhook.py::test_without_token_401_and_logged_first` |
| 19 | `app/security.py:token_ok`: `if not expected or not received: return False` | Пустой `TEAM_TOKEN` + пустой заголовок = «токен верный» | `test_gateway_client.py::test_token_check` |
| 20 | `app/outlog.py`: `"x-team-token"` из `HIDDEN_HEADERS` | Токен попадает в `webhook_log.headers` (секрет в логах) | `test_webhook.py::test_without_token_401_and_logged_first`, `::test_succeeded_webhook_sells_seat` |
| 21 | `app/routes/pay.py:pay`: `await s.commit()` после `s.add(Payment(...CREATING))` (заменили на `flush`) | Правило 4/6: строки-«замка» нет, платёж нечем привязать, состояние не сохранено до ответа | 19 тестов, напр. `test_pay.py::test_happy_path_202_and_payment_processing`, `::test_100_parallel_pay_create_one_payment`, `test_reconciler.py::test_lost_webhook_is_applied` |
| 22 | `app/routes/pay.py:pay`: в `except IntegrityError` код `202` → `409` | ТЗ 6.2 п.2 / 6.6: «все ответы 202» | `test_pay.py::test_100_parallel_pay_create_one_payment`, `::test_repeated_pay_while_processing_does_not_charge`, `::test_request_not_delivered_is_never_posted_twice` |
| 23 | `app/routes/pay.py:_is_payable`: `if booking.get("status") != "held":` → `==` | ТЗ 6.2 п.1: оплачиваются чужие статусы, `held` отвергается | 40 тестов, напр. `test_pay.py::test_not_held_409`, `::test_happy_path_202_and_payment_processing` |
| 24 | `app/routes/pay.py:_is_payable`: `expires_at > utcnow()` → `> datetime.utcnow()` (naive) | Сравнение aware/naive → `TypeError` → 500 на каждый `/pay` с `held` | 40 тестов, напр. `test_pay.py::test_happy_path_202_and_payment_processing`, `test_internal_reset.py::test_reset_clears_all_tables` |
| 25 | `app/routes/pay.py:pay`: `async with asyncio.timeout(budget):` (снять лимит внешней части) | Правило 6: `/pay` может висеть дольше 30 с | `test_pay.py::test_pay_never_longer_than_30s` |
| 26 | `app/routes/pay.py:pay`: `async with asyncio.timeout_at(deadline):` (снять общий дедлайн) | Правило 6: зависший booking-service держит `/pay` бесконечно | `test_pay.py::test_whole_pay_request_has_one_deadline` |
| 27 | `app/payflow.py:start_external_payment`: вместо `return "unknown"` при `ext is None` — повторный `create_payment` | ТЗ 6.2 п.5 / D-P19: второй POST «вслепую» → риск второго списания | `test_pay.py::test_request_not_delivered_is_never_posted_twice` |
| 28 | `app/gateway.py:list_payments`: `raise UpstreamUnavailable(...)` при `status_code >= 400` → `return []` | Ложное «платежей нет» → сверка пометит `failed` живой платёж, возможна повторная оплата | `test_gateway_client.py::test_list_payments_never_returns_false_empty[404-body0]` |
| 29 | `app/gateway.py:refund`: `if resp.status_code == 409 and "refund" in resp.text.lower(): return` | Повторный возврат после падения считается ошибкой → `needs_refund` висит вечно | `test_gateway_client.py::test_list_and_refund` |
| 30 | `app/reconciler.py:_touch`: `update(Payment)...values(updated_at=func.now())` | D-P20: «вечные» pending-строки забивают пачку, новые не проверяются | `test_reconciler.py::test_unresolved_rows_rotate_and_do_not_block_new_ones` |
| 31 | `app/reconciler.py:_reconcile_active`: `elif await _creating_too_long(svc, p.id):` → `else:` | D-P14: молодой `creating` помечается `failed`, пока `/pay` ещё ждёт платёжку | `test_reconciler.py::test_crash_before_gateway_call_marks_failed_and_pay_again` |
| 32 | `app/reconciler.py:_reconcile_active`: `await _apply_all_items(svc, p.booking_id, items, stats)` | Правило 7: дубль платёжки не возвращается | `test_reconciler.py::test_duplicate_external_charge_is_refunded` |
| 33 | `app/reconciler.py:reconcile_once`: цикл `for pid in await _unfinished(svc):` | ТЗ 6.4: начатые возвраты / mark-refunded не повторяются | `test_reconciler.py::test_interrupted_refund_is_retried`, `::test_interrupted_mark_refunded_is_retried` |
| 34 | `app/routes/webhooks.py`: `result = await handle_gateway_result(...)` → `asyncio.create_task(...)` («коммит после ответа») | Правило 6: 200 отдан до того, как состояние сохранено; падение = потеря | `test_webhook.py::test_succeeded_webhook_sells_seat`, `::test_webhook_after_expiry_refunds`, `::test_failed_then_pay_again`, `::test_webhook_before_pay_answer`, `::test_booking_down_webhook_is_200_and_deferred`, `test_reconciler.py::test_interrupted_refund_is_retried`, `::test_webhook_without_payment_id_does_not_revive_failed` |
| 35 | `app/routes/webhooks.py`: `if await svc.booking.get_booking(booking_id) is None: return await answer(404, ...)` | ТЗ 6.3 п.3: неизвестный `order_id` → не 404 | `test_webhook.py::test_unknown_order_404` |
| 36 | `app/routes/webhooks.py`: `svc.log_sm` → `svc.sm` в `webhook_received` (лог через основной пул) | D-P21: под сотней дублей лог может ждать пул | **Ни один** тест не упал (`test_100_duplicates_during_slow_confirm_are_all_logged` прошёл); честно — защита только «на нагрузку» |
| 37 | `app/reconciler.py:reconcile_cycle`: `if not got: return None` | D-P15: две сверки одновременно (лишние запросы к платёжке) | **Ни один**: `test_only_one_reconciler_at_a_time` проверяет только `any(r is not None ...)`; от двойного возврата спасает `FOR UPDATE` |
| 38 | `app/db.py:set_lock_timeout`: `SET LOCAL lock_timeout = ...` | Правило 6: ожидание блокировки строки без потолка | **Ни один** тест |
| 39 | `app/http.py:request`: `asyncio.timeout(self.total_timeout)` | Правило 6: медленная «по капле» отдача может растянуть запрос | **Ни один**: `test_real_timeout_is_enforced` всё равно проходит за счёт `httpx.Timeout` на фазу |
| 40 | `app/routes/webhooks.py`: `if status == PENDING: return await answer(200, "ignored...")` | Только диагностика | **Ни один**: `_step` и так вернёт `"pending"`, состояние не меняется |
| 41 | `app/gateway.py:create_payment`: `409` из `(408, 409, 425, 429)` | 409 от платёжки сочтётся отказом → `failed` (хотя исход неизвестен) | **Ни один** тест |
| 42 | `app/processing.py:_refund`: `GatewayRejected` в `except (UpstreamUnavailable, GatewayRejected)` | — | **Ни один**: `GatewayClient.refund` вообще не бросает `GatewayRejected`, это мёртвый (защитный) код |

Быстрый способ показать на защите: внести поломку и запустить один тест, например
```
payment-service/scripts/test.sh tests/test_processing.py::test_parallel_duplicates_confirm_once
```

---

## 4. Типичные «подложенные» баги и как найти каждый быстро

Все команды — из папки `ticket-service/payment-service`. Первое действие всегда: `git diff` / `git status` — что изменено относительно коммита.

### 4.1. Убран `FOR UPDATE`
```
grep -n "with_for_update" app/*.py
```
Должно быть **4** места: `app/payflow.py` — `attach_external` и `mark_failed_if_creating` (`s.get(Payment, payment_id, with_for_update=True)`);
`app/processing.py` — `_lock` (`with_for_update=True, populate_existing=True`) и `_resolve_payment` (`.with_for_update()`).
Тест: `tests/test_processing.py::test_parallel_duplicates_confirm_once` (ловит только `_lock`).
Отдельно проверить, что `populate_existing=True` на месте: без него сессия может вернуть старый объект из кеша.

### 4.2. Убран / испорчен частичный индекс
```
grep -n "uq_payments_active_per_booking\|uq_payments_counted_per_booking\|postgresql_where" app/models.py migrations/versions/*.py
docker exec paytest-db psql -U postgres -d payment_test -c "\d payments"
```
В обоих файлах должно быть `status IN ('creating','processing')` и `counted`. Реальная схема — из **миграции**; изменение только в `models.py` ничего не ломает.
Подвох: в условии написали `('creating','processing','failed')` или убрали `WHERE` — тогда после `failed` нельзя платить снова.
Тесты: `tests/test_schema.py`, `tests/test_pay.py::test_100_parallel_pay_create_one_payment`, `tests/test_webhook.py::test_failed_then_pay_again`.

### 4.3. Коммит после ответа / «ответ раньше сохранения»
```
grep -n "create_task\|BackgroundTasks\|background" app/ -r
grep -n "commit\|s.begin()" app/routes/pay.py app/processing.py app/payflow.py
```
Ожидаемо `create_task` только в `app/main.py` (задача сверки) и в `app/outlog.py:BatchLogWriter.put` (фоновая запись логов booking-вызовов —
бизнес-состояния не касается). Любой `create_task(handle_gateway_result(...))` или `BackgroundTasks` в роуте — баг.
В `pay.py` после `s.add(Payment(...))` должен быть `await s.commit()` **до** `start_external_payment` и до `return`.
В `processing.py` изменения делаются внутри `async with svc.sm() as s, s.begin():` — коммит при выходе из блока, до ответа.
Тесты: `test_webhook.py::test_succeeded_webhook_sells_seat` (проверяет `result == "paid"`), `test_pay.py::test_happy_path_202_and_payment_processing`.

### 4.4. Naive datetime (без часового пояса)
```
grep -rn "utcnow()\|datetime.now(\|datetime.utcnow\|fromtimestamp" app/
grep -n "DateTime(" app/models.py migrations/versions/0001_initial.py | grep -v "timezone=True"
grep -n "make_interval\|now()" app/reconciler.py
```
Правильно: `datetime.now(timezone.utc)` только в `app/timeutil.py:utcnow`; везде `DateTime(timezone=True)` (вторая команда должна вывести **пусто**);
сверка сравнивает время **в базе** (`now() - make_interval(...)`). `datetime.utcnow()` или `datetime.now()` без пояса — баг.
Ещё место: `app/timeutil.py:parse_utc` — строка `if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)`; если её убрать, бронь с naive `expires_at` даст `TypeError`.
Тест: любой `/pay`-тест, напр. `test_pay.py::test_happy_path_202_and_payment_processing`; `test_gateway_client.py::test_create_payment_is_logged_without_token` проверяет `started_at.tzinfo is not None`.

### 4.5. Перевёрнутая проверка статуса
```
grep -n '"held"\|expires_at >' app/routes/pay.py
grep -n "result == PAID\|GW_FAILED, GW_REFUNDED\|!= GW_SUCCEEDED\|status == PENDING\|ACTIVE_STATUSES" app/processing.py app/routes/webhooks.py
```
Эталон:
- `app/routes/pay.py:_is_payable` — `if booking.get("status") != "held": return False` и `expires_at > utcnow()`;
- `app/processing.py:_confirm` — `if result == PAID:`;
- `app/processing.py:_step` — `if gw_status in (GW_FAILED, GW_REFUNDED): p.status = FAILED`, затем `if gw_status != GW_SUCCEEDED: return "pending"`;
- `app/routes/webhooks.py` — `if status == PENDING: ... ignored`;
- `app/payflow.py:mark_failed_if_creating` — `p.status == CREATING and p.external_payment_id is None`.
Тесты: `test_pay.py::test_not_held_409`, `test_processing.py::test_succeeded_confirms_booking`, `::test_failed_keeps_booking_held`.

### 4.6. Проверка токена стоит раньше лога / лог убран / токен пишется в лог
```
grep -n "webhook_received\|token_ok\|webhook_finished" app/routes/webhooks.py
grep -n "HIDDEN_HEADERS" app/outlog.py
grep -n "compare_digest\|not expected or not received" app/security.py
```
Порядок в `payment_webhook`: сначала `outlog.webhook_received(...)` (строка ~30), потом `token_ok(...)` (строка ~42). Если `token_ok` выше — неавторизованные webhook не попадут в лог.
`HIDDEN_HEADERS` должен содержать `"x-team-token"`. В 401-ветке `answer(401, ..., authorized=False)` — иначе в логе `token_ok` будет `True`.
Тест: `test_webhook.py::test_without_token_401_and_logged_first` (проверяет 2 строки лога, `token_ok is False`, что `"wrong"` не в заголовках).

### 4.7. Убран `is_final` / сломан финальный статус
```
grep -n "is_final\|already_final" app/processing.py
```
Должно быть: определение `is_final` с тремя условиями и вызов `if is_final(p): return "already_final", False` в `_step` **после** блока D-P13 и **до** обработки активных.
Тест: `test_processing.py::test_duplicate_result_changes_nothing`.

### 4.8. Второй `POST /payments` «вслепую»
```
grep -rn "create_payment" app/
```
Должно быть только определение в `app/gateway.py` и **один** вызов в `app/payflow.py:start_external_payment`. Сверка платежи **не создаёт**.
Тесты: `test_pay.py::test_request_not_delivered_is_never_posted_twice`, `test_reconciler.py::test_crash_after_gateway_created_payment` (`create_calls == 0`).

### 4.9. Ложное «платежей нет» от платёжки
```
grep -n "raise UpstreamUnavailable\|return \[\]" app/gateway.py
```
В `list_payments` при любой непонятной ситуации — `raise UpstreamUnavailable`, **никогда** `return []` на ошибке.
Тест: `test_gateway_client.py::test_list_payments_never_returns_false_empty`.

### 4.10. 5xx наружу
```
grep -rn "status_code=5\|HTTPException\|raise " app/routes/
```
В роутах нет `HTTPException` и `status_code=5xx`. В `webhooks.py` есть `except TimeoutError` и `except Exception` → 200 `*_deferred`; в `pay.py` — `except Exception` вокруг внешней части.
Тесты: `test_pay.py::test_booking_service_down_is_not_5xx`, `test_webhook.py::test_bad_body_is_400_not_500`.

### 4.11. Таймауты убраны
```
grep -n "timeout" app/http.py app/routes/*.py app/config.py app/outlog.py
```
Должны быть: `httpx.Timeout(timeout)` и `asyncio.timeout(self.total_timeout)` в `http.py`; `asyncio.timeout_at(deadline)` и `asyncio.timeout(budget)` в `pay.py`;
`asyncio.timeout(svc.settings.webhook_budget_seconds)` в `webhooks.py`; `LOG_WRITE_TIMEOUT` в `outlog.py`; `lock_timeout` в `db.py`.
Тесты: `test_pay.py::test_pay_never_longer_than_30s`, `::test_whole_pay_request_has_one_deadline`, `test_gateway_client.py::test_real_timeout_is_enforced`.

### 4.12. Сверка сломана
```
grep -n "_touch\|_creating_too_long\|_apply_all_items\|_unfinished\|pg_try_advisory_lock\|pg_advisory_unlock" app/reconciler.py
```
Тесты: `test_reconciler.py` целиком (см. строки 30–33 таблицы).

### 4.13. Универсальный приём
```
git diff effffea -- payment-service/        # что поменяли с последнего коммита
payment-service/scripts/test.sh -x -q       # первый упавший тест сразу показывает, какое правило сломано
```

---

## 5. Вероятные вопросы на защите и короткие ответы

1. **Как гарантируется одно списание при 100 параллельных `/pay`?**
   Каждый `/pay` пытается вставить и закоммитить строку `creating`. Частичный уникальный индекс `uq_payments_active_per_booking` пропускает одну;
   остальные получают `IntegrityError` → 202 без вызова платёжки. Решает база, а не Python (`test_100_parallel_pay_create_one_payment`: 100×202, 1 платёж, `create_calls == 1`).

2. **Почему индекс частичный, а не просто `UNIQUE(booking_id)`?**
   Потому что после `failed` нужно разрешить новую попытку (ТЗ 6.2). `failed`, `succeeded`, `refunded` в условие не входят.

3. **Почему `creating` коммитится ДО вызова платёжки?**
   Это «замок» на бронь, и если процесс упадёт после `POST /payments`, строка останется — сверка её найдёт и привяжет внешний платёж (D-P5).

4. **Что если платёжка не ответила на `POST /payments`?**
   Повторно POST не отправляем. Смотрим `GET /payments?order_id=`. Нашли непривязанный — привязали. Не нашли — строка остаётся `creating`,
   сверка привяжет позже или через 30 с переведёт в `failed` (D-P19, `app/payflow.py:start_external_payment`).

5. **Почему webhook пишется в лог до проверки токена?**
   ТЗ 6.3 п.1: всё полученное должно быть в логе, включая неавторизованное и битое. Лог пишется в своей транзакции через отдельный пул.

6. **Токен попадает в логи?**
   Нет: `HIDDEN_HEADERS` в `app/outlog.py` выбрасывает `x-team-token`, `authorization`, `cookie`, `proxy-authorization`. В исходящих запросах токен в заголовке, а в лог пишется только URL и тело.

7. **Зачем `SELECT … FOR UPDATE` и по какой строке?**
   По строке платежа (`app/processing.py:_lock`). Два одинаковых webhook (или webhook и сверка) идут строго по очереди; второй после ожидания
   видит свежие данные (`populate_existing=True`), `is_final` → `already_final`.

8. **Что значит «финальный» платёж?**
   `app/processing.py:is_final`: `failed`; `succeeded` и `counted`; `refunded` и `booking_marked_refunded`.

9. **Почему блокировка держится во время HTTP-вызова в booking-service?**
   Так требует ТЗ 6.3 п.4: иначе два обработчика вызвали бы confirm/refund параллельно. Время ограничено HTTP-таймаутом, ожидание — `lock_timeout` 15 с (D-P11, D-P17).

10. **Webhook пришёл раньше, чем `/pay` сохранил `external_payment_id`?**
    `_resolve_payment` не найдёт строку по внешнему id, возьмёт активную строку брони под `FOR UPDATE`, запишет id и `processing`, дальше обычная обработка.
    `/pay` потом в `attach_external` увидит тот же id и вернёт True.

11. **`succeeded` после истечения брони?**
    `confirm` ответит `refund_required` → `needs_refund=true` (коммит) → `POST /refunds` → `refunded` (коммит) → `mark-refunded` → `booking_marked_refunded=true`. Бронь `refunded`, место свободно.

12. **Почему возврат идёт тремя транзакциями, а не одной?**
    Намерение сохраняется до внешнего вызова: упади процесс после `needs_refund=true` — сверка (`_unfinished`) продолжит с этого места (D-P10).

13. **Что если возврат не прошёл?**
    `_refund` вернёт `refund_deferred`, `needs_refund` остаётся. Сверка повторяет. Повторный возврат уже вернувшегося платежа (409 «already refunded») считается успехом.

14. **Потерянный webhook?**
    Сверка раз в 5 с берёт `creating/processing` старше 10 с, спрашивает `GET /payments?order_id=` и вызывает **ту же** `handle_gateway_result`.

15. **`docker kill` посреди `/pay`?**
    Незакоммиченное откатывается Postgres, закоммиченное (`creating`, `needs_refund`, `refunded`) сверка доводит. `confirm` с тем же `payment_id` идемпотентен.
    Доказано `tests/test_crash.py` (настоящий SIGKILL, второго списания нет).

16. **Зачем одна общая функция для webhook, `/pay` и сверки?**
    Чтобы дубль, поздний и потерянный webhook приходили в одно и то же состояние (D-P10).

17. **Почему никогда 5xx? Что отдаётся вместо?**
    ТЗ 6.5. `/pay`: booking недоступен / БД занята / бюджет кончился до INSERT → 409; после INSERT всегда 202. Webhook: любая ошибка после проверок → 200 с `*_deferred`/`busy`, доделает сверка.

18. **Как ограничено время (< 30 с)?**
    Один HTTP-запрос ≤ 2×5 = 10 с. `/pay` — общий дедлайн 25 с, внешняя часть ≤ 12 с. Webhook — 22 с между двумя записями лога (каждая ≤ 3 с) = ≤ 28 с (D-P18).

19. **Зачем `secrets.compare_digest` и проверка пустого токена?**
    Сравнение за постоянное время; пустой `TEAM_TOKEN` при ошибке конфигурации не должен пускать всех (`app/security.py:token_ok`).

20. **Где сравнивается время и почему UTC?**
    В базе всё `timestamptz`, сверка сравнивает `now()` базы (`_older_than`). В Python только `timeutil.utcnow()` (aware UTC) — в `_is_payable`.
    Это предварительная проверка; окончательно «истекла ли бронь» решает booking-service в `confirm` по времени своей БД.

21. **Что такое `counted` и зачем `uq_payments_counted_per_booking`?**
    `counted=true` — деньги засчитаны за бронь (confirm ответил `paid`). Индекс не даёт засчитать два платежа одной брони — правило 7 на уровне базы.

22. **Что если платёжка сделала дубль списания?**
    Сверка в `_apply_all_items` видит все платежи заказа; неизвестный `succeeded` записывается и идёт через confirm → `refund_required` → возврат (D-P12/D-P16, `test_duplicate_external_charge_is_refunded`).

23. **`failed`, а потом пришёл `succeeded` по тому же платежу?**
    Если платёжка назвала именно этот внешний id — платёж возвращается в `succeeded` и идёт в confirm (засчитать или вернуть). Без id — не оживляется (D-P13).

24. **Почему booking-service недоступен → 409, а не 503?**
    ТЗ запрещает 5xx из-за ошибок соседей; без брони платить нельзя, состояние не меняется — клиент повторит (D-P7).

25. **Какой `payment_id` уходит в booking-service и почему?**
    Наш локальный `payments.id`. Он стабилен с момента INSERT, поэтому повтор `confirm` после падения возвращает `paid`, а не `refund_required`.

26. **Зачем advisory lock в сверке и в миграциях?**
    Сверка: при нескольких воркерах проход делает один (`pg_try_advisory_lock(727002)`). Миграции: несколько реплик не мигрируют одновременно (`pg_advisory_lock(727001)` в `migrations/env.py`).

27. **Зачем отдельный пул для логов?**
    Сотня дублей ждёт блокировку строки и держит соединения основного пула; лог через отдельный пул не ждёт их (D-P21).

28. **Что делает `/internal/reset`?**
    С верным токеном — `TRUNCATE` трёх таблиц с `lock_timeout` 5 с, до 3 попыток; не вышло — 409 «busy, retry». Без токена — 401.

29. **Почему в ответе 202 бронь со статусом `held`?**
    Возвращается бронь, прочитанная в начале `/pay` (`public_booking(booking)`); оплата асинхронная, результат придёт webhook-ом.

30. **Как сверка не застревает?**
    После посещения `_touch` ставит `updated_at = now()` (строка уходит в конец очереди), проход ≤ 60 с, после 3 отказов платёжки проход к ней больше не ходит (D-P20).

---

## 6. Где документы расходились с кодом (исправлено в v1.0.0)

Агент нашёл расхождения, они исправлены в коммите `17`:
- D-P12 теперь говорит, что неизвестный `failed`/`pending` платёж записывается строкой `failed` (как в D-P16 и в коде).
- D-P6/D-P14: лимит внешней части `/pay` — 12 с; D-P17: бюджет webhook — 22 с; D-P21: пул логов 10+10.
- D-P4 и DB.md: «до и после запроса» — только для платёжки; booking-service — одна строка пачкой (D-P22).
  Если процесс упадёт посреди вызова booking-service, следа этого вызова в `outgoing_log` не будет — это осознанная цена.
- DB.md: в скрытых заголовках есть `Proxy-Authorization`.
- Комментарий у `_touch` в `app/reconciler.py` исправлен.

Остаётся отличие от ТЗ, которое надо уметь объяснить: ТЗ 6.5 приводит **пример** таймаута 10 с; у нас 5 с на фазу httpx
и 10 с на весь запрос (`total_timeout = timeout * 2`), а у каждого обработчика один общий дедлайн < 30 с (D-P18).
