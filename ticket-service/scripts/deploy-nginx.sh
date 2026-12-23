#!/bin/sh
# Deploy on a server that already runs nginx on 80/443 (Cloudflare in front).
# Run from anywhere inside the repo:  sh ticket-service/scripts/deploy-nginx.sh
# Needs: docker compose, nginx, sudo. Safe to run again after every git pull.
set -eu
cd "$(dirname "$0")/.."

DOMAINS="student7.softclub.tj student8.softclub.tj"
SITE=ticket-service.conf
export COMPOSE_FILE=docker-compose.yml:proxy/compose.nginx.yml

say()  { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fail() { printf '\033[31mОШИБКА:\033[0m %s\n' "$*" >&2; exit 1; }
env_get() { grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//'; }

say "1. Проверка .env"
[ -f .env ] || fail "нет .env. Сделайте: cp .env.example .env && chmod 600 .env, затем заполните значения (docs/DEPLOY.md)."
chmod 600 .env
for key in TEAM_TOKEN POSTGRES_PASSWORD BOOKING_DB_PASSWORD PAYMENT_DB_PASSWORD AUTH_DB_PASSWORD AUTH_SECRET ADMIN_PASSWORD; do
    value=$(env_get "$key")
    [ -n "$value" ] || fail "$key пустой в .env"
    case "$value" in dev-only-*|change-me|12345677) fail "$key в .env — тестовое значение из примера, замените его" ;; esac
done
if [ "$(env_get PAYMENT_DEMO)" != true ] && [ -z "$(env_get PAYMENT_URL)" ]; then
    fail "Укажите PAYMENT_DEMO=true либо настройте внешний шлюз"
fi
PORT=$(env_get HTTP_PORT); PORT=${PORT:-8080}
echo "ok, стек будет слушать 127.0.0.1:$PORT"

say "2. Проверка порта и nginx"
command -v nginx >/dev/null || fail "nginx не установлен"
if ss -ltnH "sport = :$PORT" 2>/dev/null | grep -q . && ! docker compose ps --status running proxy 2>/dev/null | grep -q proxy; then
    fail "порт $PORT уже занят другим процессом. Укажите свободный HTTP_PORT в .env (например 18087)."
fi
NGINX_DIR=/etc/nginx/sites-available; ENABLED=/etc/nginx/sites-enabled
[ -d "$NGINX_DIR" ] || { NGINX_DIR=/etc/nginx/conf.d; ENABLED=""; }
others=$(sudo grep -rlE "server_name[^;]*(student7|student8)\.softclub\.tj" /etc/nginx/conf.d /etc/nginx/sites-enabled 2>/dev/null \
    | grep -v "/$SITE\$" || true)
if [ -n "$others" ]; then
    echo "Эти конфиги nginx уже обслуживают наши домены (старые проекты):"
    echo "$others" | sed 's/^/  /'
    fail "отключите их (sudo rm /etc/nginx/sites-enabled/<файл>) и запустите скрипт ещё раз"
fi

say "3. Запуск стека"
docker compose config -q
docker compose up -d --build --wait --wait-timeout 300
docker compose ps

say "4. Проверка стека напрямую (без nginx)"
check() { # name, expected code, curl args...
    name=$1; want=$2; shift 2
    got=$(curl -s -o /dev/null -w '%{http_code}' -m 15 "$@" || true)
    if [ "$got" = "$want" ]; then echo "  ok   $name → $got"; else echo "  FAIL $name → $got (ждали $want)"; FAILED=1; fi
}
FAILED=0
L=http://127.0.0.1:$PORT
check "student7 GET /seats"        200 -H "Host: student7.softclub.tj" "$L/seats"
check "student7 GET / (фронт)"     200 -H "Host: student7.softclub.tj" "$L/"
check "student7 /internal закрыт"  404 -H "Host: student7.softclub.tj" -X POST "$L/internal/reset"
check "student7 reset без токена"  401 -H "Host: student7.softclub.tj" -H "Content-Type: application/json" -X POST -d '{"seats":1,"hold_seconds":1}' "$L/test/reset"
check "student8 webhook без токена" 401 -H "Host: student8.softclub.tj" -H "Content-Type: application/json" -X POST -d '{}' "$L/webhooks/payment"
check "student8 /seats закрыт"     404 -H "Host: student8.softclub.tj" "$L/seats"
check "student7 /api без входа"    401 -H "Host: student7.softclub.tj" "$L/api/auth/me"
check "student8 GET / (оплата)"   200 -H "Host: student8.softclub.tj" "$L/"
check "student8 профиль закрыт"      404 -H "Host: student8.softclub.tj" "$L/api/auth/me"
[ "$FAILED" = 0 ] || fail "стек отвечает не так, как ждали: docker compose logs --tail=100"

say "5. Сайт nginx"
if sudo test -f "$NGINX_DIR/$SITE"; then
    echo "Сохранена действующая конфигурация nginx. Для смены порта обновите её отдельно."
else
    render_site() {
        if sudo test -f /etc/letsencrypt/live/student7.softclub.tj/fullchain.pem &&
           sudo test -f /etc/letsencrypt/live/student8.softclub.tj/fullchain.pem; then
            for domain in $DOMAINS; do
                sed -e "s/__PORT__/$PORT/g" -e "s/__DOMAIN__/$domain/g" deploy/nginx/checkout-https.conf
            done
        else
            sed "s/__PORT__/$PORT/g" deploy/nginx/ticket-service.conf
        fi
    }
    render_site | sudo tee "$NGINX_DIR/$SITE" >/dev/null
fi
[ -z "$ENABLED" ] || sudo ln -sf "$NGINX_DIR/$SITE" "$ENABLED/$SITE"
sudo nginx -t
sudo systemctl reload nginx 2>/dev/null || sudo nginx -s reload
echo "ok: $NGINX_DIR/$SITE"

say "6. Проверка через домены (Cloudflare → nginx → стек)"
FAILED=0
check "https://student7 /seats"           200 "https://student7.softclub.tj/seats"
check "https://student7 / (фронт)"        200 "https://student7.softclub.tj/"
check "https://student7 /internal закрыт" 404 -X POST "https://student7.softclub.tj/internal/reset"
check "https://student8 / (оплата)"      200 "https://student8.softclub.tj/"
check "https://student8 webhook без токена" 401 -H "Content-Type: application/json" -X POST -d '{}' "https://student8.softclub.tj/webhooks/payment"
if [ "$FAILED" = 0 ]; then
    say "Готово: https://student7.softclub.tj (основной) и https://student8.softclub.tj"
else
    cat <<'MSG'

Стек и nginx работают, но через домены ответ не тот. Частые причины:
  * 521/522/525/526 от Cloudflare — Cloudflare ходит на сервер по HTTPS (режим Full).
    Выпустите сертификат, certbot сам допишет блок 443 в наш конфиг:
        sudo certbot --nginx -d student7.softclub.tj -d student8.softclub.tj
    и запустите этот скрипт ещё раз.
  * Старый сайт всё ещё отвечает — DNS ведёт не на этот сервер или кэш Cloudflare: проверьте IP сервера
    в A-записях у преподавателя.
MSG
    exit 1
fi
