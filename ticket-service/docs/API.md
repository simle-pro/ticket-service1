# API

Все времена в UTC, ISO-8601 с `Z`. Формат брони (строго как в ТЗ):
```json
{"id": "uuid", "seat_id": 15, "status": "held", "expires_at": "2027-01-11T09:05:00Z"}
```

## 1. Публичный API booking-service (Ysuf)
_Заполняет Ysuf: `GET /seats`, `POST /bookings`, `GET /bookings/{id}`, `POST /test/reset`._

## 2. Публичный API payment-service (Yahyo)
Через прокси `https://student7.softclub.tj` (и `student8`) эти пути направляются в payment-service.

### `POST /bookings/{id}/pay`
Тела нет. Ответы:
| Код | Когда | Тело |
|---|---|---|
| 202 | платёж создан или **уже в процессе** (повторный/параллельный вызов — без нового списания) | бронь `{id, seat_id, status, expires_at}` |
| 404 | брони нет или id не UUID | `{"detail": "booking not found"}` |
| 409 | бронь не `held` или истекла | `{"detail": "booking is not held", "booking": {...}}` |
| 409 | booking-service недоступен | `{"detail": "booking service unavailable, retry later"}` |

Внутри: внешний `POST {PAYMENT_URL}/payments` `{"order_id": "<booking_id>", "amount": 100}` с `X-Team-Token`.
Если платёжка не ответила — `GET {PAYMENT_URL}/payments?order_id=<booking_id>`; второй POST только если там пусто.

## 3. Внутренний контракт между сервисами (раздел 4.3 ТЗ)
Только внутри docker-сети, прокси `/internal/*` наружу не пропускает.
**Каждый** внутренний запрос несёт заголовок `X-Team-Token: <TEAM_TOKEN>`. Без него или с неверным → **401**.

### 3.1. booking-service отдаёт (реализует Ysuf, payment-service вызывает)
| Метод | Путь | Тело | Ответ |
|---|---|---|---|
| GET | `/internal/bookings/{id}` | — | 200 `{id, seat_id, status, expires_at}` с учётом истечения (просроченная `held` отдаётся как `expired`) / 404 (в т.ч. неправильный UUID) |
| POST | `/internal/bookings/{id}/confirm` | `{"payment_id": "<uuid платежа payment-service>"}` | 200 `{"result": "paid"}` или 200 `{"result": "refund_required"}` / 404 |
| POST | `/internal/bookings/{id}/mark-refunded` | `{"payment_id": "<uuid>"}` | 200 (тело любое) / 404 |

`payment_id` — это **локальный** `payments.id` payment-service (UUID строкой). Он стабилен, поэтому повторный
`confirm` тем же платежом идемпотентен.

`confirm` атомарно, в одной транзакции с `SELECT … FOR UPDATE` по брони:
| Ситуация | Действие | Ответ |
|---|---|---|
| бронь `held` и `expires_at > now()` | бронь → `paid`, `paid_payment_id` = payment_id, место → `sold` | `{"result": "paid"}` |
| бронь уже `paid` **этим же** payment_id | ничего | `{"result": "paid"}` |
| бронь уже `paid` **другим** платежом | ничего | `{"result": "refund_required"}` |
| бронь истекла / `expired` / `refunded` | бронь → `expired` (если ещё не), место → `free`, если не продано | `{"result": "refund_required"}` |
| брони нет | — | 404 |

`mark-refunded`: бронь не `paid` → `refunded`; бронь `paid` (возвращали лишний платёж) → статус не меняется. Всегда 200, если бронь есть.

Как payment-service трактует ответы booking-service:
- 5xx, таймаут (5 с), ошибка соединения, 401, неожиданное тело → «booking-service недоступен»: операция
  откладывается, её доведёт фоновая сверка. Наружу 5xx не отдаём.

### 3.2. payment-service отдаёт (реализует Yahyo, booking-service вызывает)
| Метод | Путь | Тело | Ответ |
|---|---|---|---|
| POST | `/internal/reset` | — | 200 `{"status": "ok"}`, очищает таблицы payment_db / 401 без токена |
