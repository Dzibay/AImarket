#!/usr/bin/env bash
# Прокси aimarket: ставит Caddy (systemd) и кладёт конфиг /etc/caddy/Caddyfile.
# Debian 11+ / Ubuntu 22.04+. Caddy сам выпускает сертификат Let's Encrypt на домен.
#
# Обычно запускается из админки по SSH (Caddyfile приходит в CADDYFILE_B64).
# Вручную:  sudo bash install.sh /путь/к/Caddyfile
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

say() { printf '==> %s\n' "$*"; }
die() { printf 'ОШИБКА: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "нужны права root (запустите через sudo)"
command -v apt-get >/dev/null 2>&1 || die "поддерживаются только Debian и Ubuntu (apt)"

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
if [ -n "${1:-}" ]; then
  cp "$1" "$tmp"
elif [ -n "${CADDYFILE_B64:-}" ]; then
  printf '%s' "$CADDYFILE_B64" | base64 -d > "$tmp"
else
  die "не передан Caddyfile"
fi

if ! command -v caddy >/dev/null 2>&1; then
  say "Устанавливаю Caddy"
  apt-get update -q
  apt-get install -y -q curl ca-certificates gnupg debian-keyring debian-archive-keyring apt-transport-https
  if curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
       | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg \
     && curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
       -o /etc/apt/sources.list.d/caddy-stable.list \
     && apt-get update -q \
     && apt-get install -y -q caddy; then
    say "Caddy установлен из официального репозитория"
  else
    say "Официальный репозиторий недоступен, ставлю Caddy из репозитория системы"
    rm -f /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -q
    apt-get install -y -q caddy
  fi
fi
say "$(caddy version | head -n1)"

say "Проверяю конфиг"
caddy validate --config "$tmp" --adapter caddyfile
install -m 644 "$tmp" /etc/caddy/Caddyfile

if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  say "Открываю порты 80 и 443 в ufw"
  ufw allow 80/tcp >/dev/null
  ufw allow 443/tcp >/dev/null
  ufw allow 443/udp >/dev/null
fi

systemctl enable caddy >/dev/null 2>&1 || true
if systemctl is-active --quiet caddy; then
  say "Перечитываю конфиг Caddy"
  systemctl reload caddy || systemctl restart caddy
else
  say "Запускаю Caddy"
  systemctl restart caddy
fi
sleep 2
if ! systemctl is-active --quiet caddy; then
  journalctl -u caddy -n 40 --no-pager || true
  die "Caddy не запустился (часто порт 80 или 443 занят другим веб-сервером)"
fi
say "Готово: Caddy работает"
