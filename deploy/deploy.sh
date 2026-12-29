#!/usr/bin/env bash
# Routine application update. Does not recreate the Cloudflare tunnel or credentials.
set -euo pipefail

APP_ROOT="${INTERACTIQ_APP_ROOT:-/home/ubuntu/interactiq/app}"
WEB_ROOT="${INTERACTIQ_WEB_ROOT:-/home/ubuntu/interactiq/web}"
VENV="${INTERACTIQ_VENV:-/home/ubuntu/interactiq/.venv}"
HEALTH_URL="${INTERACTIQ_HEALTH_URL:-http://127.0.0.1:8000/api/health}"
PUBLIC_URL="${INTERACTIQ_PUBLIC_BASE_URL:-}"

cd "$APP_ROOT"
if [[ -d .git ]]; then
  git pull --ff-only
fi

"$VENV/bin/pip" install -e ".[api,dev]"
"$VENV/bin/pytest" -q

if [[ -d "$WEB_ROOT/frontend" ]]; then
  (
    cd "$WEB_ROOT/frontend"
    if [[ -f .env.production ]]; then
      set -a
      # shellcheck disable=SC1091
      source .env.production
      set +a
    fi
    npm ci
    npm test
    npm run build
  )
fi

sudo systemctl restart interactiq-api.service
# Keep the named tunnel running. Restart it only if it is inactive.
if ! sudo systemctl is-active --quiet interactiq-tunnel.service; then
  sudo systemctl start interactiq-tunnel.service
fi

for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS "$HEALTH_URL" | grep -q '"status":"ok"'; then
    break
  fi
  sleep 2
done
curl -fsS "$HEALTH_URL"
echo

if [[ -n "$PUBLIC_URL" ]]; then
  curl -fsS "${PUBLIC_URL%/}/api/health"
  echo
fi

echo "Deploy finished. The public hostname is unchanged unless DNS or tunnel config was edited."
