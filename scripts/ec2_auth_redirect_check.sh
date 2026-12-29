#!/bin/bash
set -euo pipefail
echo "api_active=$(systemctl is-active interactiq-api)"
echo "tunnel_active=$(systemctl is-active interactiq-tunnel)"
echo "tunnel_pid=$(systemctl show -p MainPID --value interactiq-tunnel)"
echo "api_pid=$(systemctl show -p MainPID --value interactiq-api)"
python3 - <<'PY'
from pathlib import Path
wanted = ("INTERACTIQ_PUBLIC_BASE_URL", "INTERACTIQ_REQUIRE_AUTH", "INTERACTIQ_AUTH_REDIRECT_URL")
for line in Path("/home/ubuntu/interactiq/api.env").read_text(encoding="utf-8").splitlines():
    if line.startswith(wanted):
        print(line)
PY
curl -fsS http://127.0.0.1:8000/api/config
echo
curl -fsS -o /dev/null -w "callback_status=%{http_code}\n" http://127.0.0.1:8000/auth/callback
curl -fsS -o /dev/null -w "reset_status=%{http_code}\n" http://127.0.0.1:8000/reset-password
curl -fsS http://127.0.0.1:8000/auth/callback | grep -o 'assets/index-[^"]*' | head
