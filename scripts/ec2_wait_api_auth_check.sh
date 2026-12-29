#!/bin/bash
set -euo pipefail
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if curl -fsS http://127.0.0.1:8000/api/health >/tmp/interactiq-health.json 2>/dev/null; then
    echo "ready_after_seconds=$i"
    break
  fi
  sleep 1
done
echo "api_active=$(systemctl is-active interactiq-api)"
echo "tunnel_active=$(systemctl is-active interactiq-tunnel)"
echo "tunnel_pid=$(systemctl show -p MainPID --value interactiq-tunnel)"
echo "api_pid=$(systemctl show -p MainPID --value interactiq-api)"
if ! curl -fsS http://127.0.0.1:8000/api/config; then
  echo "api_not_ready"
  journalctl -u interactiq-api -n 40 --no-pager | sed -E 's/(key|secret|password|token)=[^ ]+/\1=redacted/Ig'
  exit 1
fi
echo
curl -fsS -o /dev/null -w "callback=%{http_code}\n" http://127.0.0.1:8000/auth/callback
curl -fsS http://127.0.0.1:8000/auth/callback | grep -o 'assets/index-[^"]*'
curl -fsS -o /dev/null -w "public_health=%{http_code}\n" https://caribbean-specifies-vast-sentence.trycloudflare.com/api/health
curl -fsS -o /dev/null -w "public_callback=%{http_code}\n" https://caribbean-specifies-vast-sentence.trycloudflare.com/auth/callback
curl -fsS https://caribbean-specifies-vast-sentence.trycloudflare.com/auth/callback | grep -o 'assets/index-[^"]*'
cd /home/ubuntu/interactiq/web
PYTHONPATH=/home/ubuntu/interactiq/web/src /home/ubuntu/interactiq/.venv/bin/python - <<'PY'
from classroom_analytics.api.auth import auth_redirect_url
print("auth_redirect_url=" + auth_redirect_url())
PY
