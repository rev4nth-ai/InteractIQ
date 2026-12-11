#!/usr/bin/env bash
# Sequential Phase 7 analyze + A1 ablation + eval (CPU, full_file default).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY=".venv/Scripts/python.exe"
OUT="outputs/phase7"
mkdir -p "$OUT" results

run_one () {
  local id="$1"
  local wav="data/raw/${id}.wav"
  echo "=== ANALYZE auto $id ==="
  "$PY" -m classroom_analytics.cli analyze "$wav" -o "$OUT/${id}_auto" \
    --recording-id "$id" --asr-model nano --language en --device cpu \
    --speaker-count auto --asr-mode full_file
  echo "=== ANALYZE fixed2 $id ==="
  "$PY" -m classroom_analytics.cli analyze "$wav" -o "$OUT/${id}_fixed2" \
    --recording-id "$id" --asr-model nano --language en --device cpu \
    --speaker-count fixed2 --asr-mode full_file
  echo "=== EVAL auto $id ==="
  "$PY" -m classroom_analytics.cli eval "$OUT/${id}_auto/$id/result.json" \
    --labels-dir labels -o "results/phase7_${id}_auto"
  echo "=== EVAL fixed2 $id ==="
  "$PY" -m classroom_analytics.cli eval "$OUT/${id}_fixed2/$id/result.json" \
    --labels-dir labels -o "results/phase7_${id}_fixed2"
}

# yt_rec_a may already be running separately under outputs/yt_rec_a
run_one yt_rec_b
run_one yt_rec_c
