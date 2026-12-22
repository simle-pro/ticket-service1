#!/usr/bin/env sh
# Runs the payment-service test suite inside python:3.12 next to a throwaway postgres:16.
# Usage: scripts/test.sh [pytest args]
set -e
cd "$(dirname "$0")/.."
docker build -q -t payment-service:dev . >/dev/null
docker network create paynet >/dev/null 2>&1 || true
if ! docker ps --format '{{.Names}}' | grep -q '^paytest-db$'; then
  docker rm -f paytest-db >/dev/null 2>&1 || true
  docker run -d --name paytest-db --network paynet \
    -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=payment_test postgres:16-alpine >/dev/null
  until docker exec paytest-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
  sleep 1
fi
docker run --rm --network paynet -v "$PWD":/app -w /app \
  -e TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@paytest-db:5432/payment_test \
  -e LIVE_BOOKING_URL -e TEAM_TOKEN \
  payment-service:dev python -m pytest -p no:cacheprovider "$@"
