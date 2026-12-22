#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f payment-service/tests/test_live_booking.py ]; then
    echo "Не найден payment-service/tests/test_live_booking.py из репозитория команды." >&2
    exit 1
fi

project="ysuf-integration-$(date +%s)-$$"
compose_integration() {
    docker compose --env-file .env.example -p "$project" \
        -f docker-compose.yml -f compose.integration.yml "$@"
}
trap 'compose_integration down --volumes --rmi local' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

compose_integration up -d --build --wait --wait-timeout 120 db booking-service payment-service
compose_integration exec -T db psql -X -U postgres -d postgres -v ON_ERROR_STOP=1 <<'SQL'
CREATE ROLE payment_tester LOGIN PASSWORD 'integration-test';
CREATE DATABASE payment_test OWNER payment_tester;
SQL
compose_integration run --rm --no-deps --build -T integration-tests
