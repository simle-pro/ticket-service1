#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
mkdir -p .private
if { [ -f .private/parter.jks ] && [ ! -s .private/password ]; } || { [ ! -f .private/parter.jks ] && [ -f .private/password ]; }; then
    echo 'Restore both signing files from your backup before building.' >&2
    exit 1
fi
if [ ! -f .private/parter.jks ]; then
    openssl rand -hex 32 > .private/password
    keytool -genkeypair -keystore .private/parter.jks -storepass:file .private/password -keypass:file .private/password \
        -alias parter -dname "CN=Parter Cinema" -keyalg RSA -keysize 3072 -validity 10000
fi
