# TESTING

## booking-service (Ysuf)
_Заполняет Ysuf (loadtest/locustfile.py — 500 параллельных POST /bookings на одно место)._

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
_Записывать сюда результаты каждого прогона автопроверки и нагрузочного теста._
