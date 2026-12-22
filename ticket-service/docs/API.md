# API

Все времена в UTC, ISO-8601 с `Z`. Формат брони (строго как в ТЗ):
```json
{"id": "uuid", "seat_id": 15, "status": "held", "expires_at": "2027-01-11T09:05:00Z"}
```

## 1. Публичный API booking-service (Ysuf)
| Запрос | Данные | Успех | Ошибки |
| --- | --- | --- | --- |
| `GET /seats` | Без тела | 200, массив вида `[{"id":1,"status":"free"}]` по возрастанию номера | — |
| `POST /bookings` | `{"seat_id":15}` | 201, бронь в формате выше | 404, если места нет. 409, если оно занято |
| `GET /bookings/{id}` | UUID в пути | 200, бронь с актуальным статусом | 404 для неизвестного или неверного UUID |
| `POST /test/reset` | `{"seats":100,"hold_seconds":10}` и `X-Team-Token` | 200 `{"status":"ok"}` после сброса обеих баз | 401 для неверного или отсутствующего токена. 409, если сброс платежей не подтверждён |

Номера мест — целые числа. При сбросе оба параметра должны быть целыми положительными числами в пределах `integer` PostgreSQL. Ошибка валидации тела даёт 422. Формат ошибок приложения — `{"detail":"…"}`. Служебный `GET /health` проверяет соединение с базой, через прокси он закрыт.

Статусы места — `free`, `held` и `sold`. Статусы брони — `held`, `expired`, `paid` и `refunded`. Поле `expires_at` всегда указывает срок ожидания оплаты. После оплаты срок действия билета хранится отдельно в `valid_until` и в публичный ответ не добавляется.

**Сброс удаляет данные обоих сервисов.** Запускайте его между сценариями на тестовом стенде. Сначала фиксируется новый зал `1..seats` и срок брони, затем вызывается `POST /internal/reset`. Если сервис платежей не подтвердил удаление, зал уже сброшен. Дождитесь готовности обоих сервисов и повторите весь запрос с тем же телом.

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
| 409 | БД перегружена / общий лимит 25 с истёк до создания платежа (ничего не списано) | `{"detail": "payment service busy, retry later"}` |

Внутри: внешний `POST {PAYMENT_URL}/payments` `{"order_id": "<booking_id>", "amount": 100}` с `X-Team-Token`.
Если платёжка не ответила — `GET {PAYMENT_URL}/payments?order_id=<booking_id>`: нашли платёж → привязали.
Второй `POST /payments` внутри `/pay` **никогда** не отправляется. Если платежа нет, строка остаётся `creating`
(повторный `/pay` всё ещё 202 без списания), сверка через 30 с переводит её в `failed`, после чего можно платить снова.
Весь запрос укладывается в `PAY_BUDGET_SECONDS` = 25 с.

### `POST /webhooks/payment`
Вызывает внешняя платёжка. Заголовок `X-Team-Token` обязателен.
Тело (разбор терпимый): `{"payment_id": "<внешний id>", "order_id": "<booking_id>", "status": "succeeded" | "failed"}`;
вместо `payment_id` принимается `id` / `external_payment_id`. Без `order_id` — ищем бронь по нашему платежу.

| Код | Когда |
|---|---|
| 200 `{"status": "ok", "result": "..."}` | обработан, повтор (`already_final`), не финальный статус (`ignored`) или отложен до сверки (`*_deferred`, `busy`) |
| 401 | нет или неверный `X-Team-Token` (webhook всё равно записан в `webhook_log`) |
| 404 | `order_id` неизвестен booking-service (или не UUID) |
| 400 | тело не JSON-объект или нет `order_id` |

`result` (для диагностики, автопроверке важен только код):
- итог: `paid`, `failed`, `refund_done`, `already_final` (повтор), `ignored: not a final status`, `pending`, `noop`;
- промежуточные (дальше доделает сверка): `refund_required`, `refunded_at_gateway`, `confirm_deferred`, `refund_deferred`,
  `mark_refunded_deferred`, `busy`, `timeout_deferred`, `error_deferred`;
- `unknown_payment`, `payment_not_found` — платёж не найден (например, после reset).
Весь запрос (между двумя записями в лог) ограничен `WEBHOOK_BUDGET_SECONDS` = 22 с.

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
| бронь `held` и `expires_at > now()` | бронь → `paid`, сохраняются `paid_payment_id`, `paid_at` и `valid_until`, место → `sold` | `{"result": "paid"}` |
| бронь уже `paid` **этим же** payment_id | ничего | `{"result": "paid"}` |
| бронь уже `paid` **другим** платежом | ничего | `{"result": "refund_required"}` |
| бронь истекла / `expired` / `refunded` | просроченная `held` → `expired`, статус `refunded` сохраняется. Чужую активную бронь не затрагиваем | `{"result": "refund_required"}` |
| брони нет | — | 404 |

`mark-refunded`: бронь не `paid` → `refunded`; бронь `paid` (возвращали лишний платёж) → статус не меняется. Всегда 200, если бронь есть.

Как payment-service трактует ответы booking-service:
- 5xx, таймаут (5 с), ошибка соединения, 401, неожиданное тело → «booking-service недоступен»: операция
  откладывается, её доведёт фоновая сверка. Наружу 5xx не отдаём.

### 3.2. payment-service отдаёт (реализует Yahyo, booking-service вызывает)
| Метод | Путь | Тело | Ответ |
|---|---|---|---|
| POST | `/internal/reset` | — | 200 `{"status": "ok"}`, очищает таблицы payment_db / 401 без токена / 409 `{"detail": "busy, retry"}`, если 3 раза не удалось взять блокировку (повторить) |

### 3.3. Списки для админки (вызывает auth-service, только с `X-Team-Token`)
Добавлены поверх контракта 4.3, существующие пути не менялись. Наружу через прокси не открыты.

| Сервис | Запрос | Ответ |
|---|---|---|
| booking-service | `GET /internal/bookings?limit=200` (1–1000) | 200, массив броней, новые сверху: `{id, seat_id, status, expires_at, created_at, paid_payment_id, paid_at, valid_until}`. Статус с учётом истечения (только в ответе, в БД не пишется). 401 без токена, 422 при неверном `limit` |
| payment-service | `GET /internal/payments?limit=200&booking_id=<uuid>` | 200 `{"payments": [{id, booking_id, external_payment_id, status, counted, needs_refund, booking_marked_refunded, created_at, updated_at}]}`, новые сверху. Неверный `booking_id` → пустой список. 401 без токена, 503 если база недоступна |

