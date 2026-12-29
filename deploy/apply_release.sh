#!/usr/bin/env bash
# Install a release archive on the InteractIQ host. Restores the old version if anything fails.
# Usage: apply_release.sh /tmp/interactiq_release.tgz [migration.sql ...]
# Leaves alone: api.env, recordings, the database (except named migrations), and the tunnel.
set -euo pipefail

ARCHIVE="${1:?Usage: apply_release.sh <archive.tgz> [migration.sql ...]}"
shift
ROOT="${INTERACTIQ_ROOT:-/home/ubuntu/interactiq}"
DATA="${INTERACTIQ_DATA_DIR:-/home/ubuntu/interactiq-data/sessions}"
APP="$ROOT/web"
PY="$ROOT/.venv/bin/python"
HEALTH="http://127.0.0.1:8000/api/health"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
STAGE="$ROOT/staging-$STAMP"
BACKUP="$ROOT/backups/web-$STAMP"

say() { echo "[$(date -u +%H:%M:%S)] $*"; }
healthy() {
  for _ in $(seq 1 45); do
    if curl -fsS -m 10 "$HEALTH" 2>/dev/null | grep -q '"status":"ok"'; then return 0; fi
    sleep 2
  done
  return 1
}

say "Checking the archive"
if tar -tzf "$ARCHIVE" | grep -E '(^|/)(\.env[^/]*|api\.env|node_modules|\.venv|__pycache__)(/|$)|\.(pem|key|wav|mp3|m4a|mp4|webm|mkv|db)$' | grep -v '\.env\.example$'; then
  echo "The archive contains files that must not be deployed." >&2
  exit 1
fi
if grep -lsE '"status": "processing"' "$DATA"/*/session.json; then
  echo "An analysis is running. Try again when it has finished." >&2
  exit 1
fi

mkdir -p "$STAGE" "$ROOT/backups"
trap 'rm -rf "$STAGE"' EXIT
tar -xzf "$ARCHIVE" -C "$STAGE"
test -f "$STAGE/frontend/dist/index.html"

say "Running the test suite on the new version"
# Without PYTHONPATH, processes started by a test would load the installed version instead of the new one.
(cd "$STAGE" && env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$STAGE/src" INTERACTIQ_LOAD_DOTENV=0 "$PY" -m pytest -q -p no:cacheprovider 2>&1 | tail -4; exit "${PIPESTATUS[0]}")

for migration in "$@"; do
  say "Applying $migration"
  "$PY" "$STAGE/deploy/apply_migration.py" "$STAGE/db/migrations/$migration" "$ROOT/api.env"
done

say "Backing up to $BACKUP"
cp -a "$APP" "$BACKUP"

rollback() {
  say "FAILED. Restoring $BACKUP"
  rsync -a --delete --exclude /data/ "$BACKUP/" "$APP/"
  sudo systemctl restart interactiq-api
  if healthy; then say "The previous version is running again."; else say "The previous version did not become healthy. Check: journalctl -u interactiq-api"; fi
  exit 1
}
trap rollback ERR

say "Installing"
rsync -a --delete --exclude /data/ "$STAGE/" "$APP/"
sudo systemctl daemon-reload
sudo systemctl restart interactiq-api
healthy
test "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/)" = 200
trap - ERR
rm -rf "$STAGE"
trap - EXIT
say "Installed. To go back: rsync -a --delete --exclude /data/ $BACKUP/ $APP/ && sudo systemctl restart interactiq-api"
