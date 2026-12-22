#!/usr/bin/env sh
# Runs the auth-service tests inside python:3.12 next to a throwaway postgres:16.
# Usage: scripts/test.sh [pytest args]
set -e
cd "$(dirname "$0")/.."
docker build -q -t auth-service:dev . >/dev/null
docker network create authnet >/dev/null 2>&1 || true
if ! docker ps --format '{{.Names}}' | grep -q '^authtest-db$'; then
  docker rm -f authtest-db >/dev/null 2>&1 || true
  docker run -d --name authtest-db --network authnet \
    -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=auth_test postgres:16-alpine >/dev/null
  until docker exec authtest-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
  sleep 1
fi
docker run --rm --network authnet -v "$PWD":/app -w /app \
  -e TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@authtest-db:5432/auth_test \
  auth-service:dev python -m pytest -p no:cacheprovider "$@"
