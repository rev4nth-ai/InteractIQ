#!/usr/bin/env bash
# One-time named-tunnel setup. Routine deploys must not run this script.
set -euo pipefail

HOSTNAME="${INTERACTIQ_TUNNEL_HOSTNAME:-}"
TUNNEL_NAME="${INTERACTIQ_TUNNEL_NAME:-interactiq-api}"
CONFIG_DIR="/etc/cloudflared"

if [[ -z "$HOSTNAME" ]]; then
  echo "Set INTERACTIQ_TUNNEL_HOSTNAME to a hostname on a domain you control." >&2
  echo "Example: api.example.com" >&2
  exit 1
fi

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared is not installed." >&2
  exit 1
fi

if [[ ! -f "$HOME/.cloudflared/cert.pem" && ! -f /root/.cloudflared/cert.pem ]]; then
  echo "Run 'cloudflared tunnel login' as the owner first. Do not invent a domain." >&2
  exit 1
fi

if ! cloudflared tunnel list | grep -q "$TUNNEL_NAME"; then
  cloudflared tunnel create "$TUNNEL_NAME"
fi

TUNNEL_ID="$(cloudflared tunnel list | awk -v name="$TUNNEL_NAME" '$2 == name { print $1; exit }')"
if [[ -z "$TUNNEL_ID" ]]; then
  echo "Could not read the named tunnel id." >&2
  exit 1
fi

sudo mkdir -p "$CONFIG_DIR"
CRED_SRC=""
for candidate in "$HOME/.cloudflared/${TUNNEL_ID}.json" "/root/.cloudflared/${TUNNEL_ID}.json"; do
  if [[ -f "$candidate" ]]; then
    CRED_SRC="$candidate"
    break
  fi
done
if [[ -z "$CRED_SRC" ]]; then
  echo "Tunnel credentials were not found. Recreate them only during first-time setup." >&2
  exit 1
fi

sudo cp "$CRED_SRC" "$CONFIG_DIR/${TUNNEL_ID}.json"
sudo chmod 600 "$CONFIG_DIR/${TUNNEL_ID}.json"
sudo tee "$CONFIG_DIR/config.yml" >/dev/null <<EOF
tunnel: ${TUNNEL_ID}
credentials-file: ${CONFIG_DIR}/${TUNNEL_ID}.json
ingress:
  - hostname: ${HOSTNAME}
    service: http://127.0.0.1:8000
  - service: http_status:404
EOF

cloudflared tunnel route dns "$TUNNEL_NAME" "$HOSTNAME"
sudo cp "$(dirname "$0")/interactiq-tunnel.service" /etc/systemd/system/interactiq-tunnel.service
sudo systemctl daemon-reload
sudo systemctl enable --now interactiq-tunnel.service
echo "Named tunnel is configured for https://${HOSTNAME}"
echo "Do not recreate this tunnel during application updates."
