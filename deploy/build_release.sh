#!/usr/bin/env bash
# Build a release archive on a development machine (needs Node). Contains source and the built UI only.
# Usage: deploy/build_release.sh <output.tgz>
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:?Usage: build_release.sh <output.tgz>}"
test -f frontend/dist/index.html || { echo "Run 'npm run build' in frontend first." >&2; exit 1; }
tar -czf "$OUT" --force-local \
  --exclude='__pycache__' --exclude='*.pyc' --exclude='*.egg-info' --exclude='node_modules' --exclude='*.tsbuildinfo' \
  README.md pyproject.toml .env.example src tests db deploy labels schemas docs \
  frontend/dist frontend/src frontend/public frontend/index.html frontend/package.json frontend/package-lock.json frontend/tsconfig.json frontend/vite.config.ts
tar -tzf "$OUT" --force-local | wc -l
