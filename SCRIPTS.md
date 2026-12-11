# Scripts reference (InteractIQ)

## CLI (install: `pip install -e .`)

```bash
classroom-analytics analyze AUDIO.wav -o outputs --recording-id ID \
  --asr-model nano --language en --device cpu \
  --asr-mode full_file|per_segment \
  --speaker-count auto|fixed2|oracle

classroom-analytics eval outputs/ID/result.json --labels-dir labels -o results
```

Default ASR mode remains **`full_file`**. `per_segment` is experimental VAD-gated ASR.

## Data prep

- `scripts/prepare_audio.py` — local mono 16 kHz WAV + provenance (no download).

## Phase 7

- `scripts/finalize_phase7_results.py` — compile measured eval JSON/MD.
- `scripts/run_phase7_remaining.ps1` / `run_phase7_watchdog.ps1` / `run_phase7_until_done.ps1` — long CPU batch runners.

## Phase 8

- `scripts/profile_pipeline.py` — stage timings + RTF + RSS → `reports/phase8_performance_profile.*`
- `scripts/phase8_rescore_questions.py` — re-run question detector on existing `result.json` (no ASR).

## Privacy

- `scripts/check_privacy.py` — ensure no audio staged for commit.
