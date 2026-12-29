#!/bin/bash
set -euo pipefail
ENV=/home/ubuntu/interactiq/api.env
NEW=https://yield-ships-coupon-dressing.trycloudflare.com
python3 - <<'PY'
from pathlib import Path
path = Path("/home/ubuntu/interactiq/api.env")
text = path.read_text(encoding="utf-8")
lines = []
found = False
for line in text.splitlines():
    if line.startswith("INTERACTIQ_PUBLIC_BASE_URL="):
        lines.append("INTERACTIQ_PUBLIC_BASE_URL=https://yield-ships-coupon-dressing.trycloudflare.com")
        found = True
    else:
        lines.append(line)
if not found:
    lines.append("INTERACTIQ_PUBLIC_BASE_URL=https://yield-ships-coupon-dressing.trycloudflare.com")
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("public_base_updated")
PY
chmod 600 "$ENV"
sudo systemctl restart interactiq-api
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if curl -fsS http://127.0.0.1:8000/api/config >/tmp/interactiq-config.json 2>/dev/null; then
    echo "ready_after_seconds=$i"
    break
  fi
  sleep 1
done
echo "api=$(systemctl is-active interactiq-api)"
echo "tunnel=$(systemctl is-active interactiq-tunnel)"
echo "tunnel_pid=$(systemctl show -p MainPID --value interactiq-tunnel)"
python3 - <<'PY'
import json
print(json.load(open("/tmp/interactiq-config.json")))
PY
