# API

Все времена указаны в UTC в формате ISO-8601 с `Z`. На каждый фильм приходится свой набор мест. Передавайте `film_id` от 1 до 4 в запросе мест и в теле бронирования. По умолчанию используется фильм 1. Неизвестный номер фильма приводит к ответу 422. Бронь места 15 на фильм 2 оставляет место 15 для остальных фильмов свободным, если его ещё никто не занял.

Для совместимости с первоначальным ТЗ публичные и внутренние ответы booking-service для первого фильма сохраняют прежний набор полей. Для остальных фильмов в бронь добавляется `film_id`. Например, бронь на первый фильм выглядит так.

```json
{"id": "uuid", "seat_id": 15, "status": "held", "expires_at": "2027-01-11T09:05:00Z"}
```

## 1. Публичный API booking-service (Ysuf)
| Запрос | Данные | Успех | Ошибки |
| --- | --- | --- | --- |
| `GET /seats?film_id=2` | Параметр необязателен | 200, места выбранного фильма в виде `[{"id":1,"status":"free"}]` по возрастанию номера | 422 для неизвестного фильма |
| `POST /bookings` | `{"seat_id":15,"film_id":2}` | 201, бронь с UUID и сроком оплаты | 404 для отсутствующего места, 409 для занятого места этого фильма, 422 при ошибке валидации |
| `GET /bookings/{id}` | UUID в пути | 200, бронь с актуальным статусом | 404 для неизвестного или неверного UUID |
| `POST /test/reset` | `{"seats":100,"hold_seconds":10}` и `X-Team-Token` | 200 `{"status":"ok"}` после сброса обеих баз | 401 для неверного или отсутствующего токена. 409, если сброс платежей не подтверждён |

Номера мест — целые числа. При сбросе оба параметра должны быть целыми положительными числами в пределах `integer` PostgreSQL. Ошибка валидации тела даёт 422. Формат ошибок приложения — `{"detail":"…"}`. Служебный `GET /health` проверяет соединение с базой, через прокси он закрыт.

Статусы места — `free`, `held` и `sold`. Статусы брони — `held`, `expired`, `paid`, `cancelled` и `refunded`. Поле `expires_at` всегда указывает срок ожидания оплаты. После оплаты срок действия билета хранится отдельно в `valid_until` и в публичный ответ не добавляется.

**Сброс удаляет брони, платежи, пополнения и демо-карты.** Запускайте его между сценариями на тестовом стенде. Сначала для всех четырёх фильмов заново создаются места `1..seats` и задаётся общий срок бронирования. Затем вызывается `POST /internal/reset`. Если сервис платежей не подтвердил удаление, зал уже сброшен. Дождитесь готовности обоих сервисов и повторите весь запрос с тем же телом.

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
| booking-service | `GET /internal/bookings/{id}/details` | 200, одна бронь в том же формате + `refund_payment_id`, `cancelled_at`. 404 если нет |
| booking-service | `POST /internal/bookings/{id}/cancel` `{"window_seconds": 1200 \| null}` | 200 `{result: "cancelled", status, payment_id}`. `held` → `cancelled`, место свободно. `paid` → `cancelled`, только если с оплаты прошло не больше `window_seconds` (`null` — без ограничения); `payment_id` — что вернуть. Повтор → тот же ответ. 409 `{reason: "too_late"}` или `{reason: "not_cancellable"}` (истекла, уже возвращена). 404 если нет |
| payment-service | `POST /internal/bookings/{id}/refund` `{"payment_id"}` | Засчитанный платёж становится «нужен возврат» и идёт обычным путём: `POST /refunds` в шлюз, затем `mark-refunded` в booking-service (бронь → `refunded`). 200 `{result: "refunded" \| "refunding"}`; если шлюз недоступен, возврат доделает reconciler. Повтор не возвращает деньги второй раз. 404 чужой платёж, 409 платёж не оплачен |
| payment-service | `GET /internal/payments?limit=200&booking_id=<uuid>` | 200 `{"payments": [{id, booking_id, external_payment_id, status, counted, needs_refund, booking_marked_refunded, created_at, updated_at}]}`, новые сверху. Неверный `booking_id` → пустой список. 401 без токена, 503 если база недоступна |

## 4. API аккаунтов (auth-service, `/api/*`, только на student7)
Сайт и Android-приложение используют маршруты с авторизацией. В успешных ответах создания, просмотра и списка броней через `/api` идентификатор фильма присутствует и для первого фильма. Публичные маршруты из разделов 1–2 по-прежнему доступны без входа для автопроверки.
Вход: заголовок `Authorization: Bearer <token>`. Ошибки приходят в формате `{"detail": "текст для человека"}`.

В ответах на создание брони, просмотр брони и запрос «Мои билеты» заголовок `X-Server-Time-Ms` передаёт серверное время в миллисекундах от начала эпохи Unix. Интерфейс по нему сверяет часы устройства. Срок брони определяет поле `expires_at` на сервере.
Если booking-service или payment-service недоступен, ответ **503**.

| Запрос | Кто | Ответ |
|---|---|---|
| `POST /api/auth/register` `{"username","password"}` | все | 201 `{token, user}`. Логин: 3–32 символа `A-Z a-z 0-9 _ . -`, без учёта регистра; пароль 8–128. 409 если логин занят, 422 если не подходит |
| `POST /api/auth/login` `{"username","password"}` | все | 200 `{token, user}`. 401 неверно, 403 заблокирован, 429 после 5 ошибок за минуту |
| `GET /api/auth/me` | вошедший | 200 `user` = `{id, username, role: buyer\|admin, blocked, created_at}` |
| `POST /api/auth/guest` | без входа | 201 с гостевой сессией на 180 дней |
| `POST /api/bookings` с `seat_id`, `film_id` и необязательным `replace_id` | гость или пользователь | 201 с ID брони, `film_id`, `seat_id`, `status`, `expires_at` и 10-значной строкой `payment_code`. Первое нажатие закрепляет кресло на 600 секунд. При смене места в том же зале сохраняется срок и меняются ID и код. Конфликт 409 оставляет прежнее место за владельцем. Чужая бронь даёт 404 |
| `POST /api/bookings/{id}/release` | владелец | 200 при снятии неоплаченной брони. Повтор или оплаченный билет даёт 409 без возврата денег |
| `GET /api/bookings/{id}` | владелец или админ | 200 со статусом. Действующий код доступен только владельцу на основном сайте. Чек доступен владельцу после оплаты. Чужая бронь даёт 404 |
| `POST /api/bookings/{id}/handoff` | владелец на student7 | Одноразовый ключ на 90 секунд. В URL после `#` передаются ключ и настройки отображения. Код оплаты и токен гостя остаются на основном сайте |
| `POST /api/auth/exchange` | ключ на student8 | 200 с сессией на 30 минут только для этой брони и карты. Повтор даёт 401 |
| `POST /api/bookings/{id}/pay` с `code` | владелец через student8 | 202 при принятии, 402 при недостатке денег, 403 при неверном коде, 409 при закрытой брони. После пяти ошибок блокировка на 30 секунд и ответ 429 |
| `GET /api/wallet`, `POST /api/wallet/top-up` | владелец | Баланс и пополнение на 1–10 000 сомони. Повтор того же `request_id` с тем же `amount` не зачисляет сумму ещё раз |
| `POST /api/race` | гость или пользователь на student7 | 300 попыток занять одно кресло в изолированном зале. Повтор в течение 10 секунд даёт 429 |
| *(команда, не HTTP)* `python -m app.createsuperuser` | в контейнере | создать админа или повысить пользователя, см. DEPLOY.md |
| `POST /api/auth/password` `{"old_password","new_password"}` | вошедший | 200. 400 неверный текущий пароль, 422 новый короче 8, 429 после 5 ошибок за минуту |
| `POST /api/bookings/{id}/cancel` | владелец или админ | 200 `{status, refund: null \| "refunded" \| "refunding" \| "pending"}`. Покупатель: неоплаченную — пока идёт таймер, оплаченную — в течение `CANCEL_WINDOW_SECONDS` (20 мин) после оплаты, деньги возвращаются. Админ: любую, без ограничения. 409 `detail` «только в течение 20 минут» или «уже нельзя отменить», 503 если сервис зала недоступен (ничего не отменено) |
| `GET /api/me/bookings` | вошедший | 200 `{"bookings": [{id, seat_id, film_id, status, expires_at, created_at, paid_at, cancelled_at, refunded_payment}], "cancel_window_seconds": 1200}`, новые сверху; брони, удалённые сбросом зала, исчезают |
| `GET /api/admin/overview?film_id=2` | админ | `{film_id, seats: {total, free, held, sold}, users: {total, admins}}`. Места относятся к выбранному фильму, пользователи общие. По умолчанию показан фильм 1 |
| `GET /api/admin/bookings?limit=` | админ | все брони (раздел 3.3) + `film_id` и `username` (`null` — бронь через API без аккаунта) |
| `GET /api/admin/payments?limit=` | админ | все платежи (раздел 3.3) + `username`, `seat_id`, `film_id`. Без связи с аккаунтом эти три поля равны `null` |
| `GET /api/admin/users` | админ | `{"users": [user + bookings]}` |
| `PATCH /api/admin/users/{id}` `{"role"?, "blocked"?}` | админ | 200 `user`. Свою учётку менять нельзя (400), поэтому хотя бы один админ остаётся всегда |
| `POST /api/admin/reset` `{"seats","hold_seconds"}` | админ | как `/test/reset`, но `TEAM_TOKEN` хранится на сервере; привязки броней к пользователям очищаются |

Админ создаётся при каждом старте из `ADMIN_USERNAME`/`ADMIN_PASSWORD`. Если такой пользователь уже есть, ему возвращаются роль admin и доступ, а пароль не меняется.

