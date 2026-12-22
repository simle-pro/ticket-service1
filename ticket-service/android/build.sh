#!/bin/sh
set -eu
cd "$(dirname "$0")"
sh setup.sh
. ./.private/mobile.env
export PARTER_SIGN_PASS="$(cat .private/password)"
(cd ../frontend && VITE_PAYMENTS_ENABLED="${VITE_PAYMENTS_ENABLED:-false}" npm run build)
./gradlew :app:assembleRelease "-PparterHost=$PARTER_HOST" "$@"
cp app/build/outputs/apk/release/app-release.apk Parter.apk
