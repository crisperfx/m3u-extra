#!/bin/sh
set -eu

mkdir -p /unshackle /root/.config
if [ ! -e /root/.config/unshackle ]; then
  ln -sfn /unshackle /root/.config/unshackle
fi

if [ -n "${WEB_USER:-}" ] && [ -n "${WEB_PASSWORD:-}" ]; then
  ttyd -W -i 0.0.0.0 -p "${TERMINAL_PORT:-7681}" -P 30 -w /unshackle -c "${WEB_USER}:${WEB_PASSWORD}" bash -l &
else
  echo "Terminal disabled: set WEB_USER and WEB_PASSWORD" >&2
fi

exec waitress-serve --host=0.0.0.0 --port="${PORT:-8000}" --threads=16 app:app
