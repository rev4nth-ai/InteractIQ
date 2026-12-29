#!/usr/bin/env bash
# Roll back application code only. Tunnel credentials and DNS stay in place.
set -euo pipefail

APP_ROOT="${INTERACTIQ_APP_ROOT:-/home/ubuntu/interactiq/app}"
TARGET="${1:-}"
if [[ -z "$TARGET" ]]; then
  echo "Usage: rollback.sh <git-ref>" >&2
  exit 1
fi

cd "$APP_ROOT"
git fetch --all --tags
git checkout "$TARGET"
"$(dirname "$0")/deploy.sh"
