#!/bin/sh
set -eu
cd "$(dirname "$0")"
# Public HTTPS is the default. LAN builds must be explicitly requested and
# must never be copied to the public download directory.
if [ -n "${PARTER_HOST:-}" ]; then
    sh setup.sh
    output="Parter-lan.apk"
else
    sh signing.sh
    output="Parter.apk"
fi
(cd ../frontend && VITE_PAYMENTS_ENABLED=true npm run build)
export PARTER_SIGN_PASS="$(cat .private/password)"
./gradlew :app:assembleRelease "$@" "-PparterHost=${PARTER_HOST:-}"
cp app/build/outputs/apk/release/app-release.apk "$output"
printf 'Android · %s\n' "$output"
