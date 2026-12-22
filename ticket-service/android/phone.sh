#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
set -a
. ./android/.private/mobile.env
set +a
case "${1:-start}" in
    start) docker compose -f docker-compose.yml -f android/compose.mobile.yml up --no-deps -d phone ;;
    stop) docker compose -f docker-compose.yml -f android/compose.mobile.yml stop phone ;;
    *) echo 'Используйте start или stop' >&2; exit 2 ;;
esac
