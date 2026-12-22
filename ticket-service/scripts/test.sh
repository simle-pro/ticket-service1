#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
run_compose_test() {
  docker compose -p ysuf-booking-tests -f compose.test.yml "$@"
}
trap 'run_compose_test down' EXIT
run_compose_test up -d --wait db-test
run_compose_test run --rm --no-deps --build tests
