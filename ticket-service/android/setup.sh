#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
host=${PARTER_HOST:-$(ipconfig getifaddr en0)}
python3 - "$host" <<'PY'
import ipaddress, sys
addr = ipaddress.IPv4Address(sys.argv[1])
if not any(addr in ipaddress.ip_network(net) for net in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")):
    sys.exit("Введите частный IPv4-адрес Wi-Fi в PARTER_HOST")
PY
mkdir -p .private/resources/raw .private/resources/values .private/tls
if [ ! -f .private/ca.key ]; then
    openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 1825 -subj "/CN=Parter Local CA" \
        -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -keyout .private/ca.key -out .private/resources/raw/parter_ca.crt
fi
if [ ! -f .private/tls/server.crt ] || ! openssl x509 -in .private/tls/server.crt -checkip "$host" -noout | grep -q "does match" || ! openssl x509 -in .private/tls/server.crt -checkend 86400 -noout; then
    openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$host" -keyout .private/tls/server.key -out .private/request.csr
    printf 'subjectAltName=IP:%s\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n' "$host" > .private/server.ext
    openssl x509 -req -days 365 -sha256 -in .private/request.csr -CA .private/resources/raw/parter_ca.crt -CAkey .private/ca.key \
        -set_serial "0x$(openssl rand -hex 16)" -extfile .private/server.ext -out .private/tls/server.crt
fi
if [ ! -f .private/device ]; then openssl rand -hex 24 > .private/device; fi
printf '<resources><string name="installation" translatable="false">%s</string></resources>\n' "$(cat .private/device)" > .private/resources/values/device.xml
printf 'PARTER_HOST=%s\nPARTER_DEVICE=%s\n' "$host" "$(cat .private/device)" > .private/mobile.env
if [ ! -f .private/parter.jks ]; then
    openssl rand -hex 32 > .private/password
    keytool -genkeypair -keystore .private/parter.jks -storepass:file .private/password -keypass:file .private/password \
        -alias parter -dname "CN=Parter Cinema" -keyalg RSA -keysize 3072 -validity 10000
fi
printf 'Партер · HTTPS %s:8443\n' "$host"
