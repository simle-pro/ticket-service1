# payment-service — памятка для будущих сессий

Владелец: **Yahyo**. Зона: «Транзакции» (ТЗ `../docs/TZ.md`, раздел 6 и контракт 4.3).
booking-service, docker-compose.yml, proxy/, db/, frontend/ принадлежат Ysuf — **не трогать**.

## Что делает сервис
- `POST /bookings/{id}/pay` — правило 4 (одно списание на бронь).
- `POST /webhooks/payment` — правила 4, 5 (лог первым, токен → 401, FOR UPDATE, повтор = no-op).
- Общая функция `app/processing.py:handle_gateway_result` — её зовут webhook, /pay и сверка.
- Фоновая сверка `app/reconciler.py` — правила 6, 7 (потерянные webhook, падения, недоделанные возвраты).
- `POST /internal/reset` — очистка payment_db (только с X-Team-Token, наружу не открыт).

## Инварианты (нельзя ломать)
1. Частичный уникальный индекс `uq_payments_active_per_booking` (status IN creating/processing).
2. Индекс `uq_payments_counted_per_booking` — максимум один засчитанный платёж на бронь (правило 7).
3. Каждое изменение состояния коммитится **до** ответа клиенту.
4. Время только UTC: `app/timeutil.utcnow()`, в БД `timestamptz`, `now()` базы.
5. Таймаут на каждый HTTP-запрос; ошибка внешнего сервиса никогда не 5xx.
6. Внешний `POST /payments` вслепую не повторяем: сначала `GET /payments?order_id=`.
7. Webhook сначала пишется в `webhook_log`, потом всё остальное. Токен в лог не пишем.

## Running tests
`payment-service/scripts/test.sh` — собирает образ python:3.12, поднимает postgres:16 в docker
и запускает pytest. Заглушки: `tests/mock_booking.py` (контракт 4.3), `tests/fake_gateway.py`.
Против настоящего booking-service: `LIVE_BOOKING_URL=http://... TEAM_TOKEN=... scripts/test.sh tests/test_live_booking.py`.

## Git
- Ветка `yahyo/payment-service`, в main не коммитить и не пушить.
- Сообщение коммита — только следующий номер (1, 2, 3 …), без подписей и Co-Authored-By.
- `git add` только конкретные пути: payment-service/, docs/, .env.example, loadtest/ (свои файлы), .claude/agents/payment-*.
- `.env` не коммитить. Каждый коммит = код + запись в docs/CHANGELOG.md.
- Теги: payment-v0.1.0, v0.2.0, v0.3.0, v1.0.0.

## Агенты
payment-tester → payment-reviewer → исправления → payment-docs → коммит → push.
payment-defense-coach пишет docs/DEFENSE_YAHYO.md в конце.
