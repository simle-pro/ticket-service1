# CHANGELOG

Формат записи — раздел 3 ТЗ. Новые записи сверху.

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
