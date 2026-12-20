#!/bin/sh
set -eu

if [ -n "${WEB_USER:-}" ] && [ -n "${WEB_PASSWORD:-}" ]; then
  ttyd -W -i 0.0.0.0 -p "${TERMINAL_PORT:-7681}" -P 30 -c "${WEB_USER}:${WEB_PASSWORD}" bash -lc 'export PATH="/opt/unshackle/bin:/usr/local/bin:$PATH"; cd /unshackle 2>/dev/null || cd /; exec bash -l' &
else
  echo "Terminal disabled: set WEB_USER and WEB_PASSWORD" >&2
fi

exec waitress-serve --host=0.0.0.0 --port="${PORT:-8000}" --threads=16 app:app
