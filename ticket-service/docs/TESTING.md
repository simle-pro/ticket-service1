# TESTING

## booking-service (Ysuf)
Из каталога `ticket-service/` выполните две команды. Достаточно Docker с Compose, поддерживающим `!override`. Обе команды создают собственные тестовые базы.

```sh
sh scripts/test.sh
sh scripts/test-integration.sh
```

Первая проверяет форматирование и линтер Ruff, запускает mypy в строгом режиме и pytest с PostgreSQL 16. Для отдельного запуска через Python 3.12 установите `booking-service/requirements-dev.txt` и запустите `pytest` из `booking-service/`. Без `TEST_DATABASE_URL` пропускаются тесты PostgreSQL. При ручном запуске указывайте только отдельную расходную базу с именем `booking_test`, её данные очищаются.

Вторая команда запускает изолированную сеть и отдельный PostgreSQL в памяти. Процесс тестов загружает настоящее приложение платежей с `FakeGateway` и использует выделенную `payment_test`. Запросы `GET`, `confirm` и `mark-refunded` идут по HTTP в настоящий контейнер зала. Его `/test/reset` обращается к работающему контейнеру платежей. Порты хоста не публикуются. Переменные рабочего стенда для этих адресов не используются.

### Проверки 22 декабря 2026 года

| Проверка | Результат локального запуска |
| --- | --- |
| Сервис зала | 21 тест пройден. Ruff и mypy без ошибок |
| Платёжный сервис из `main` | 87 тестов пройдено отдельно от `test_live_booking.py` |
| Совместный контракт | Все 6 тестов `test_live_booking.py` прошли. Проверены в том числе дубли webhook, успешная оплата и возврат при опоздании |
| Параллельные брони | Два запуска Locust по 500 покупателей. В каждом ровно один ответ 201, 499 ответов 409, ноль 5xx. Во втором запуске с обоими сервисами медиана 300 мс и p95 около 380 мс |
| Параллельные подтверждения | Из 20 разных идентификаторов платежа засчитан один. Остальные 19 получили `refund_required` |
| Перезапуск | После SIGKILL и `docker compose up -d --wait` сохранились UUID, оплаченная бронь, 7 мест и срок брони 12 секунд |
| Реальное время | При `TICKET_SECONDS=20` оплаченная бронь сохранила `paid`, место стало свободным. Старая квитанция не помешала следующей брони |
| Прокси и базы | Маршруты брони и платежей проверены через локальный Caddy. `/internal/*`, `/docs` и `/health` извне ответили 404. Роли PostgreSQL не имеют доступа к базе соседнего сервиса |

В тесте уникальности намеренная попытка вставить вторую активную бронь должна привести к `UniqueViolationError`. Нагрузочный тест описан в [loadtest/README.md](../loadtest/README.md). Он использует одно свободное место и не сбрасывает базу.

### Какие ошибки проверяются отдельно

- Если сравнить срок с началом транзакции, подтверждение после ожидания блокировки может принять просроченную бронь. Это проверяет `test_confirmation_cannot_use_stale_time_after_lock_wait`.
- Если освобождать место при каждом старом возврате, можно снять чужую новую бронь. Это проверяет `test_late_payment_cannot_release_new_hold`.
- При сбросе платежей внутри блокировки зала сервисы могут ждать друг друга. Вызов вынесен за пределы транзакции, отказ и повтор проверяются отдельными тестами.
- PostgreSQL не допускает нулевой байт в `text`. Некорректный идентификатор платежа отбрасывается с 422 до записи.

Проверка выполнялась локально. Автопроверка преподавателя, публичный HTTPS и подключение реального внешнего шлюза ещё не подтверждены.

## payment-service (Yahyo)

### Автотесты (pytest)
```bash
ticket-service/payment-service/scripts/test.sh          # все тесты
ticket-service/payment-service/scripts/test.sh -k webhook -v
```
Скрипт собирает образ `python:3.12-slim` с зависимостями, поднимает `postgres:16-alpine` в docker
(контейнер `paytest-db`, сеть `paynet`) и запускает pytest. Схема создаётся настоящей миграцией Alembic.
booking-service заменён заглушкой `tests/mock_booking.py` (точно по контракту 4.3), внешняя платёжка —
`tests/fake_gateway.py` (умеет таймауты, потерянные ответы, 500, дубли, медленные ответы).

| Сценарий из ТЗ 6.6 | Тест |
|---|---|
| 100 параллельных `/pay` → один платёж, все 202 | `test_pay.py::test_100_parallel_pay_create_one_payment` |
| Повторный webhook ничего не меняет | `test_webhook.py::test_repeated_webhook_changes_nothing`, `test_processing.py::test_parallel_duplicates_confirm_once` |
| Webhook `succeeded` после истечения брони → возврат, бронь `refunded` | `test_webhook.py::test_webhook_after_expiry_refunds` |
| Webhook без токена → 401 (и записан в лог) | `test_webhook.py::test_without_token_401_and_logged_first` |
| `failed` → бронь `held`, повторная оплата | `test_webhook.py::test_failed_then_pay_again` |
| Падение посреди оплаты → сверка всё исправляет | `test_reconciler.py::test_crash_*`, `test_crash.py` (настоящий SIGKILL процесса) |
| Все запросы и webhook в логах | `test_gateway_client.py::test_create_payment_is_logged_without_token`, `test_webhook.py` |
| Нет 5xx при отказах платёжки / booking-service | `test_pay.py::test_gateway_down_*`, `test_booking_service_down_is_not_5xx`, `test_webhook.py::test_booking_down_*` |

### Проверка против настоящего booking-service
```bash
LIVE_BOOKING_URL=http://localhost:8001 TEAM_TOKEN=<токен> ticket-service/payment-service/scripts/test.sh tests/test_live_booking.py -v
```
(booking-service должен быть доступен из docker-контейнера тестов: для локального сервиса используйте
адрес хоста, например `http://host.docker.internal:8001` или IP docker-сети.)

### Нагрузочный тест (Locust)
`loadtest/locustfile_payment.py` — через публичный домен, как автопроверка:
```bash
pip install locust==2.48.0 requests
TEAM_TOKEN=<токен> locust -f loadtest/locustfile_payment.py --host https://student7.softclub.tj \
    --headless -u 500 -r 100 -t 60s
```
- 500 пользователей платят **одну** общую бронь → только 202/409, ни одного 5xx; в payment_db
  ровно один платёж по этой брони (`SELECT count(*) FROM payments WHERE booking_id = '<id>'`).
- каждый пользователь бронирует своё место и платит несколько раз → 202/409.
- webhook без токена → 401; оплата несуществующей брони → 404.
Любой 5xx Locust считает ошибкой (правило 6).

### Результаты
**2026-12-22, payment-service v1.0.0 (Yahyo), локально:**
- pytest: 87 passed, 6 skipped (`test_live_booking.py` — ждёт настоящий booking-service); 3 полных прогона подряд — зелёные.
- `docker build` образа payment-service — ок; контейнер стартует, `alembic upgrade head` проходит, `/health` → 200.
- Нагрузка на настоящем процессе uvicorn (заглушка booking + тестовая платёжка по HTTP, 1200 одновременных запросов:
  500 `/pay` одной брони + 500 `/pay` разных броней + 200 webhook без токена): 1000/1000 `/pay` → 202,
  по общей брони **ровно 1 платёж**, **0 ответов 5xx**, 200 webhook → 401. Время ~36 с (узкое место — тестовая заглушка в одном процессе).
- Найденные под нагрузкой баги и исправления — D-P22 (пул httpx 200 → 1000, пакетная запись логов booking-service).
- Найденный нестабильный тест: `test_crash.py` иногда убивал процесс до того, как последний POST дошёл до платёжки
  (тест ждал 6 списаний). Исправлен тест: kill только после того, как платёжка приняла все POST.

Результаты автопроверки преподавателя — записать после деплоя.
