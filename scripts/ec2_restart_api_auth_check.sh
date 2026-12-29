#!/bin/bash
set -euo pipefail
sudo systemctl restart interactiq-api
sleep 2
echo "api_active=$(systemctl is-active interactiq-api)"
echo "tunnel_active=$(systemctl is-active interactiq-tunnel)"
echo "tunnel_pid=$(systemctl show -p MainPID --value interactiq-tunnel)"
echo "api_pid=$(systemctl show -p MainPID --value interactiq-api)"
curl -fsS http://127.0.0.1:8000/api/config
echo
curl -fsS -o /dev/null -w "callback=%{http_code}\n" http://127.0.0.1:8000/auth/callback
curl -fsS http://127.0.0.1:8000/auth/callback | grep -o 'assets/index-[^"]*'
curl -fsS -o /dev/null -w "public_health=%{http_code}\n" https://caribbean-specifies-vast-sentence.trycloudflare.com/api/health
curl -fsS -o /dev/null -w "public_callback=%{http_code}\n" https://caribbean-specifies-vast-sentence.trycloudflare.com/auth/callback
curl -fsS https://caribbean-specifies-vast-sentence.trycloudflare.com/auth/callback | grep -o 'assets/index-[^"]*'
# Confirm the running module exposes the production redirect builder.
cd /home/ubuntu/interactiq/web
PYTHONPATH=/home/ubuntu/interactiq/web/src /home/ubuntu/interactiq/.venv/bin/python - <<'PY'
from classroom_analytics.api.auth import auth_redirect_url
print("auth_redirect_url=" + auth_redirect_url())
PY
