# CHANGELOG

Формат записи — раздел 3 ТЗ. Новые записи сверху.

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
