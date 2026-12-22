# CHANGELOG

Формат записи — раздел 3 ТЗ. Новые записи сверху.

## 2026-12-22 — Yahyo (внутренние списки для админки; payment-service v1.1.0)
**Что:** `GET /internal/bookings` в booking-service и `GET /internal/payments` в payment-service. Это последние брони и платежи для страницы администратора, доступ только с `X-Team-Token`.
**Зачем:** админка (auth-service) показывает все брони, в том числе сделанные через API без аккаунта, и все платежи.
**Затронуто:** API (новые внутренние пути, API.md раздел 3.3). Публичный API, контракт 4.3 и БД без изменений: оба запроса только читают.
**Важно для напарника:** booking-service: `BookingRepository.list_bookings`, `BookingService.recent`, схема `AdminBookingOut`. Просроченная `held` в списке показывается как `expired`, в базе при этом ничего не меняется.
**Проверки:** booking-service — ruff, формат, mypy, 22 теста; payment-service — новые тесты списка, 87+1 тестов.

## 2026-12-22 — Yahyo (frontend v0.2.0: админка и самопроверка)
**Что:** вкладка «Сброс зала» стала «Админкой». В ней общий токен команды, сводка зала, сброс и кнопка «Запустить тест». Тест (`frontend/src/selftest.ts`) за ~6 с выполняет 19 проверок с отчётом по каждому шагу (ожидание, результат, запросы и ответы) и в конце восстанавливает зал. Отчёт можно скопировать или скачать. Описание в FRONTEND.md.
**Зачем:** проверять живой стенд одной кнопкой и показывать результат на защите.
**Затронуто:** только `frontend/`. Тест сбрасывает зал, поэтому перед запуском нужно подтверждение. Токен хранится в sessionStorage и в отчёт не попадает.
**Важно для напарника:** —
**Проверки:** vitest 16/16, в том числе прогон самопроверки против поддельного бэкенда: проходит на корректном, ловит двойную бронь, останавливается при неверном токене. В Chrome против всего стека: 19/19 за 6,5 с, зал восстановлен до 100 свободных мест. Сценарий зала прошёл заново после переименования вкладки.

## 2026-12-22 — Yahyo (деплой за nginx)
**Что:** режим запуска на сервере, где уже работает nginx, а домены стоят за Cloudflare. Добавлены `proxy/Caddyfile.nginx` (Caddy без своего HTTPS, маршруты по `Host`: student7 — всё публичное и фронт, student8 — только платёжные пути, остальные хосты 404), `proxy/compose.nginx.yml`, сайт `deploy/nginx/ticket-service.conf` (реальный IP из `CF-Connecting-IP`, таймауты 60 с) и скрипт `scripts/deploy-nginx.sh` (проверки `.env`, порта и чужих конфигов, запуск, проверки напрямую и через домены). DEPLOY.md: новый основной раздел.
**Зачем:** сейчас на `student7` отвечает чужой сайт на Next.js, на `student8` — Django, оба за Cloudflare. Значит, порты 80/443 на сервере заняты nginx, и вариант «Caddy сам на 80/443» там не запустится.
**Затронуто:** только новые файлы; `docker-compose.yml`, `routes.caddy`, API и БД без изменений. Старый вариант `proxy/compose.prod.yml` сохранён.
**Важно для напарника:** на сервере запускать `sh scripts/deploy-nginx.sh`. Старые конфиги nginx для student7/student8 нужно отключить.
**Проверки:** локально стек в этом режиме и nginx 1.29 с тем же конфигом: маршруты по доменам 11/11; через nginx 500 броней одного места → 1×201 и 499×409; 1000 `/pay` → 1000×202; сценарии оплаты 16/16. Запрос `/%2e%2e/internal/reset` nginx отклоняет сам с ответом 400. Скрипт прогнан с заглушками sudo/nginx: тестовый `.env` отклонён, шаги 1–5 прошли, шаг 6 честно упал, потому что домены ещё ведут на старый сервер.

## 2026-12-22 — Yahyo (frontend v0.1.0)
**Что:** фронтенд `frontend/` (React + Vite + TS): схема зала с местами дугой перед экраном, бронь кликом, панель брони с таймером по часам сервера и кнопкой «Оплатить», ожидание подтверждения оплаты, «Мои брони» (localStorage), форма сброса зала с токеном команды. Образ nginx, тесты и сборка выполняются при `docker build`. Описание в [FRONTEND.md](FRONTEND.md).
**Зачем:** демонстрация работы обоих сервисов на защите.
**Затронуто:** `docker-compose.yml`: новый сервис `frontend`, proxy ждёт его healthcheck. `proxy/routes.caddy`: `GET /`, `/favicon.svg`, `/assets/*` → `frontend:80`. API, контракт 4.3 и БД без изменений, `/internal/*` закрыт как раньше.
**Важно для напарника:** изменены твои `docker-compose.yml` и `proxy/routes.caddy` (по согласованию). Подробно в HANDOFF_YSUF.md, раздел 7.
**Проверки:** 13 тестов vitest; браузерный сценарий (Chrome headless) против всего стека: бронь, чужое место занято, «место только что заняли», оплата → webhook → «Оплачено», «Мои брони», сброс с неверным и верным токеном, истечение брони, мобильный экран без горизонтальной прокрутки. Проверки бэкенда через прокси после изменений: 28/28 и 16/16.

## 2026-12-22 — Yahyo (payment-service v1.0.1)
**Что:** исправлены аннотации типов по mypy: `booking_client.confirm`/`mark_refunded` возвращают точные `Literal`, `payflow.known_external_ids` отбрасывает `None`, в `start_external_payment` у найденного платежа отдельная переменная. В тестах убран неиспользуемый импорт, `raise … from None` в заглушке booking-service. Поведение не менялось.
**Зачем:** чистая статическая проверка (`ruff`, `mypy` без ошибок) перед сдачей.
**Затронуто:** только код payment-service, API и БД без изменений.
**Важно для напарника:** ничего.
**Проверки:** ruff и mypy — 0 ошибок; 87 тестов payment-service прошли.

## 2026-12-22 — Ysuf

**Что:** добавлены FastAPI-сервис зала, публичные и внутренние маршруты раздела 5, транзакционное бронирование, истечение брони и билета, обработка подтверждений и возвратов. Подключены PostgreSQL 16, Docker Compose и Caddy для обоих доменов.

**Зачем:** правила 1, 2, 3 и 6. Защита от повторной продажи во время действия билета и от запоздалых сообщений по предыдущей брони.

**Затронуто:** `seats`, `bookings`, `settings`, активный уникальный индекс и два индекса сроков. В `.env.example` добавлены `TICKET_SECONDS`, `HTTP_PORT`, `POSTGRES_PASSWORD`, `BOOKING_DB_PASSWORD`, `PAYMENT_DB_PASSWORD`, тестовые `TEST_DATABASE_URL` и `LIVE_BOOKING_URL`. Обновлены адреса раздельных ролей БД. В контейнерах также доступен `DATABASE_URL`. В [DEPLOY.md](DEPLOY.md) перечислены все параметры. Обновлены API, DB, RULES, DECISIONS, TESTING и инструкции запуска.

**Важно для напарника:** форма брони и `payment_id` остаются прежними. После коммита зала вызывается `/internal/reset` с повтором при 409. Срок билета по уточнённому заданию составляет 3 часа, режим `TICKET_SECONDS=0` сохраняет бессрочную продажу. Решение нужно сверить с преподавателем.

**Проверки:** 21 тест зала, 87 тестов платежей и 6 тестов связки прошли. В двух локальных прогонах по 500 запросов получено по одной брони, по 499 конфликтов и ни одного 5xx. Причины ошибок на границах срока, при запоздалом возврате и при блокировках описаны в [TESTING.md](TESTING.md).

## 2026-12-22 — Yahyo (payment-service v1.0.0)
**Что:** финал payment-service:
- нагрузочная проверка на настоящем процессе выявила и исправила: пул httpx 200 → 1000 соединений (очередь ожидания съедала CPU), вызовы booking-service логируются одной строкой пачками (`BatchLogWriter`), пул логов 10+10 (D-P22);
- исправлен нестабильный `test_crash.py` (гонка в самом тесте);
- docs/DEFENSE_YAHYO.md (агент payment-defense-coach): объяснение кода, пути запросов, таблица «удалят строку» из 42 строк (проверена реальным запуском тестов), подброшенные баги, 30 вопросов;
- документы сверены с кодом (DECISIONS D-P4/D-P12/D-P14/D-P17/D-P21, DB.md), результаты в docs/TESTING.md.
Версия сервиса 1.0.0. Тесты: 87 passed, 6 skipped (live), 0 ответов 5xx под нагрузкой 1200 запросов.
**Зачем:** правила 4, 5, 6, 7; сдача.
**Затронуто:** `LOG_DB_POOL_SIZE` по умолчанию 10; формат `outgoing_log` не менялся.
**Важно для напарника:** payment-service открывает до 60 соединений к Postgres. Прочитать docs/HANDOFF_YSUF.md.

## 2026-12-22 — Yahyo (payment-service v0.3.0)
**Что:** исправления по финальному ревью (агент payment-reviewer):
- внутри `/pay` больше нет повторного `POST /payments` (D-P19) — исключён путь к двойному списанию при медленной платёжке;
- один общий дедлайн на запрос: `/pay` 25 с (`PAY_BUDGET_SECONDS`), webhook 22 с между записями лога (`WEBHOOK_BUDGET_SECONDS`);
- сверка: посещённые строки уходят в конец очереди, проход ≤ 60 с, при недоступной платёжке проход останавливается (D-P20);
- отдельный пул соединений для логов (`LOG_DB_POOL_SIZE`=5, `LOG_DB_MAX_OVERFLOW`=10): 100 дублей webhook при медленном confirm — все 100 записаны в `webhook_log` (D-P21);
- docs/API.md: добавлены все коды 409 и значения `result`.
**Зачем:** правила 4, 5, 6, 7.
**Затронуто:** новые переменные `PAY_BUDGET_SECONDS`, `LOG_DB_POOL_SIZE`, `LOG_DB_MAX_OVERFLOW`; `WEBHOOK_BUDGET_SECONDS` по умолчанию 22.
**Важно для напарника:** payment-service открывает до 55 соединений к Postgres (после v1.0.0 — до 60) — держи в уме `max_connections` (по умолчанию 100) вместе с пулом booking-service.

## 2026-12-22 — Yahyo (payment-service v0.3.0)
**Что:** тесты от агента payment-tester: `tests/test_crash.py` (настоящий процесс uvicorn убивается SIGKILL посреди 18 параллельных `/pay`, после перезапуска сверка доводит всё до конца: 6 броней `paid`, 6 внешних платежей, ни одного второго списания и возврата); `tests/test_live_booking.py` (контракт 4.3 и полный путь оплаты против настоящего booking-service, запускается при `LIVE_BOOKING_URL`). Итого: 82 passed, 6 skipped (live).
**Зачем:** ТЗ 6.6 («docker kill payment-service во время оплат»), проверка связки с booking-service.
**Затронуто:** только тесты.
**Важно для напарника:** когда booking-service будет готов — запусти `test_live_booking.py` (см. HANDOFF_YSUF.md).

## 2026-12-22 — Yahyo (payment-service v0.3.0)
**Что:** docs/RULES.md (правила 4, 5, 6, 7 для payment-service), docs/HANDOFF_YSUF.md (что нужно от booking-service, docker-compose, proxy, как проверить связку).
**Зачем:** сдача: RULES.md обязателен; передача контракта напарнику.
**Затронуто:** только docs.
**Важно для напарника:** прочитать docs/HANDOFF_YSUF.md.

## 2026-12-22 — Yahyo (payment-service v0.3.0)
**Что:** нагрузочный сценарий `loadtest/locustfile_payment.py` (500 пользователей платят одну бронь + свои брони + webhook без токена), раздел payment в docs/TESTING.md.
**Зачем:** неделя 3, «500 запросов, без 5xx», правило 4 под нагрузкой.
**Затронуто:** loadtest/ (новый файл, `locustfile.py` Ysuf не трогал), docs/TESTING.md.
**Важно для напарника:** сценарий использует ваши `POST /test/reset` и `POST /bookings`; запускать после деплоя.

## 2026-12-22 — Yahyo (payment-service v0.3.0)
**Что:** исправления по ревью этапа v0.2.0 (агент payment-reviewer):
- любой внешний платёж, который мы увидели, но не смогли привязать, записывается строкой (`succeeded` → confirm/возврат, иначе `failed` с внешним id); сверка 15 минут перепроверяет такие `failed` и все платежи заказа в платёжке — поздний успех не теряется (правило 7);
- `failed` → `succeeded` только если платёжка назвала именно этот внешний id (webhook без `payment_id` не «оживляет» неудачный платёж);
- общий бюджет времени: `/pay` ≤ 13 + `PAY_EXTERNAL_BUDGET_SECONDS` (12) с, webhook ≤ 13 + `WEBHOOK_BUDGET_SECONDS` (14) с — меньше 30 с;
- ошибки БД (в т.ч. таймаут пула) в `/pay` → 409, в обработке → «busy», доделает сверка; не 5xx.
Версия сервиса 0.3.0 (возвраты и сверка готовы).
**Зачем:** правила 6, 7.
**Затронуто:** новая переменная `WEBHOOK_BUDGET_SECONDS`; `PAY_EXTERNAL_BUDGET_SECONDS` по умолчанию 12.
**Важно для напарника:** ничего.

## 2026-12-22 — Yahyo (payment-service v0.3.0-dev)
**Что:** `POST /internal/reset` (`app/routes/internal.py`): проверка `X-Team-Token` → 401; `TRUNCATE payments, webhook_log, outgoing_log RESTART IDENTITY` с `lock_timeout` 5 с (до 3 попыток), иначе 409 «busy».
**Зачем:** раздел 4.3 ТЗ (payment-service отдаёт), нужен для `/test/reset` booking-service.
**Затронуто:** API (внутренний `POST /internal/reset`), DB (очистка всех таблиц payment_db).
**Важно для напарника:** вызывать `/internal/reset` **после** коммита своей транзакции reset (иначе возможна взаимная блокировка: наш платёж ждёт ваш `confirm`, а TRUNCATE ждёт наш платёж). Ответ 200 `{"status":"ok"}`; при 409 — повторить.

## 2026-12-22 — Yahyo (payment-service v0.3.0-dev)
**Что:** фоновая сверка `app/reconciler.py` (запускается в lifespan, раз в `RECONCILE_INTERVAL_SECONDS`=5 с): платежи `creating`/`processing` старше `RECONCILE_AFTER_SECONDS`=10 с → `GET /payments?order_id=` → та же функция `handle_gateway_result`; `creating` без внешнего платежа дольше `CREATING_FAIL_AFTER_SECONDS`=30 с → `failed` (можно платить снова); недоделанные confirm / возвраты / mark-refunded повторяются; лишние успешные внешние платежи по брони возвращаются. Одновременно работает одна сверка (`pg_try_advisory_lock`), возраст считается по `now()` базы.
**Зачем:** неделя 3, раздел 6.4 ТЗ, правила 6, 7 (потерянные webhook, падение посреди оплаты, недоделанные возвраты).
**Затронуто:** новые переменные `RECONCILE_ENABLED`, `RECONCILE_INTERVAL_SECONDS`, `RECONCILE_AFTER_SECONDS`, `CREATING_FAIL_AFTER_SECONDS`.
**Важно для напарника:** сверка вызывает `confirm`/`mark-refunded` повторно — они должны быть идемпотентны (контракт 4.3 это уже требует).

## 2026-12-22 — Yahyo (payment-service v0.2.0)
**Что:** `POST /webhooks/payment` (`app/routes/webhooks.py`): 1) сначала запись в `webhook_log` (сырое тело, заголовки без токена); 2) `X-Team-Token` → 401; 3) `order_id` неизвестен booking-service → 404; 4–5) общая функция `handle_gateway_result` (FOR UPDATE, финальный платёж → ничего); 6) 200. Плохое тело → 400, любая внутренняя ошибка → 200 + «доделает сверка», никогда не 5xx. Версия сервиса 0.2.0.
**Зачем:** неделя 2, раздел 6.3 ТЗ, правила 4, 5.
**Затронуто:** API (публичный `POST /webhooks/payment`).
**Важно для напарника:** прокси должен направлять `POST /webhooks/payment` в payment-service; webhook проверяет бронь через `GET /internal/bookings/{id}`.

## 2026-12-22 — Yahyo (payment-service v0.2.0-dev)
**Что:** общая функция обработки результата платежа `app/processing.py:handle_gateway_result` — её вызывают webhook, `/pay` и сверка. Поиск платежа по `external_payment_id`, иначе по `order_id` (активный платёж брони). Каждый шаг — отдельная транзакция с `SELECT … FOR UPDATE`: `succeeded` → `confirm` → `paid` (`counted=true`) или `refund_required` (`needs_refund=true`) → `POST /refunds` → `refunded` → `mark-refunded`. `failed` → платёж `failed`, бронь не трогаем. Финальный платёж → ничего не делаем.
**Зачем:** неделя 2, разделы 6.3–6.4 ТЗ, правила 4, 5, 7.
**Затронуто:** логика переходов статусов платежа (описана в docs/DB.md).
**Важно для напарника:** `confirm` может прийти повторно с тем же `payment_id` — должен отвечать `paid` (идемпотентно). `mark-refunded` может прийти для `paid` брони (возврат лишнего платежа) — статус не менять.

## 2026-12-21 — Yahyo (payment-service v0.2.0-dev)
**Что:** исправления по ревью этапа v0.1.0 (агент payment-reviewer):
- `GET /payments` больше не может вернуть ложное «платежей нет»: 404/непонятный ответ/элемент без id → «исход неизвестен» (иначе возможен второй платёж).
- `POST /refunds`: 409 считается успехом только если в ответе «refund» (уже возвращён); иначе возврат будет повторён.
- статус платёжки `refunded` распознаётся отдельно.
- общий лимит времени на весь HTTP-запрос (2 × `HTTP_TIMEOUT_SECONDS`) + лимит 3 с на запись лога.
- проверка `X-Team-Token` через `secrets.compare_digest`; пустой `TEAM_TOKEN` не пускает никого.
- Dockerfile: не root, HEALTHCHECK, по умолчанию 1 uvicorn worker (`WEB_CONCURRENCY`), пул 20+20.
- заглушка booking: место освобождается, только если его не держит другая активная бронь.
**Зачем:** правила 4, 6, 7.
**Затронуто:** новая переменная `WEB_CONCURRENCY` (по умолчанию 1), `DB_POOL_SIZE`/`DB_MAX_OVERFLOW` (20/20).
**Важно для напарника:** в `confirm` при истёкшей брони освобождать место **только если оно занято этой бронью** (не трогать место, которое уже держит новая бронь).

## 2026-12-21 — Yahyo (payment-service v0.2.0-dev)
**Что:** `POST /bookings/{id}/pay` (`app/routes/pay.py`, `app/payflow.py`): проверка брони в booking-service (нет → 404, не `held`/истекла → 409), вставка платежа `creating` (частичный уникальный индекс → повторный `/pay` получает 202 без нового списания), внешний `POST /payments`, сохранение `external_payment_id`, статус `processing`, ответ 202 + бронь. Потерянный ответ платёжки → сначала `GET /payments?order_id=`, повторный POST только если платёжка подтвердила, что платежа нет. 4xx платёжки → платёж `failed`, можно платить снова.
**Зачем:** неделя 2, раздел 6.2 ТЗ, правило 4.
**Затронуто:** API (публичный `POST /bookings/{id}/pay`), новая переменная `PAY_EXTERNAL_BUDGET_SECONDS` (20 с).
**Важно для напарника:** прокси должен направлять `POST /bookings/{id}/pay` в payment-service. booking-service недоступен → `/pay` отвечает 409 (не 5xx).

## 2026-12-21 — Yahyo (payment-service v0.1.0)
**Что:** клиент к booking-service `app/booking_client.py` строго по контракту 4.3 (GET booking, confirm, mark-refunded, заголовок `X-Team-Token`, таймаут, лог в `outgoing_log`). Заглушка `tests/mock_booking.py` повторяет контракт 4.3 (можно запустить отдельно через uvicorn). Заполнен docs/API.md (внутренний контракт).
**Зачем:** неделя 1, раздел 4.3 ТЗ; booking-service ещё не готов — тестируемся на заглушке.
**Затронуто:** API (внутренний, без изменений контракта; уточнено: `payment_id` = локальный UUID платежа payment-service).
**Важно для напарника:** в `confirm`/`mark-refunded` приходит `payment_id` — UUID строкой; сравнивать как строку. Ответ `confirm` — строго `{"result": "paid"}` или `{"result": "refund_required"}`.

## 2026-12-21 — Yahyo (payment-service v0.1.0)
**Что:** клиент к внешней платёжке `app/gateway.py` (`POST /payments`, `GET /payments?order_id=`, `POST /refunds`) на базе `app/http.py`: таймаут на каждый запрос (`HTTP_TIMEOUT_SECONDS`, 5 с), каждый запрос пишется в `outgoing_log` до отправки и дополняется ответом/ошибкой после. Заголовок `X-Team-Token` на каждом запросе, в лог не пишется. Тестовая платёжка `tests/fake_gateway.py`.
**Зачем:** неделя 1, разделы 6.1, 6.5 ТЗ (логи, таймауты).
**Затронуто:** новые переменные `HTTP_TIMEOUT_SECONDS`, `PAYMENT_AMOUNT` (необязательные, есть значения по умолчанию).
**Важно для напарника:** ничего.

## 2026-12-21 — Yahyo (payment-service v0.1.0)
**Что:** таблицы `payments`, `webhook_log`, `outgoing_log` и индексы (`app/models.py`, миграция Alembic `0001_initial`). Контейнер выполняет `alembic upgrade head` перед стартом (с advisory lock).
**Зачем:** неделя 1, раздел 6.1 ТЗ; правило 4 (`uq_payments_active_per_booking`), правило 7 (`uq_payments_counted_per_booking`).
**Затронуто:** DB payment_db (все таблицы новые), docs/DB.md.
**Важно для напарника:** база `payment_db` должна существовать (создаётся в `db/init.sql`), таблицы payment-service создаёт сам.

## 2026-12-21 — Yahyo (payment-service v0.1.0)
**Что:** каркас payment-service: `app/main.py` (FastAPI, version из `app/__init__.py`), `config.py` (pydantic-settings), `db.py` (async SQLAlchemy + asyncpg, пул), `GET /health`, Dockerfile (python:3.12-slim), requirements.txt с точными версиями, `scripts/test.sh` (pytest в docker с postgres:16).
**Зачем:** неделя 1, каркас сервиса.
**Затронуто:** новый endpoint `GET /health` (только внутренний), `.env.example` (переменные payment-service).
**Важно для напарника:** сервис слушает порт 8000; читает `PAYMENT_DATABASE_URL` (или `DATABASE_URL`), `BOOKING_SERVICE_URL`, `PAYMENT_URL`, `TEAM_TOKEN`.

## 2026-12-21 — Yahyo (payment-service v0.1.0)
**Что:** ветка `yahyo/payment-service`, агенты `.claude/agents/payment-*`, памятка `payment-service/CLAUDE.md`.
**Зачем:** неделя 1, подготовка рабочего процесса для payment-service.
**Затронуто:** только инструменты разработки, код сервиса не менялся.
**Важно для напарника:** ничего не требуется.
