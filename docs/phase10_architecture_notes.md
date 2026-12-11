# InteractIQ architecture notes (Phase 10)

## Defaults that changed (behavior)

| Knob | Prior | Phase 10 |
|------|-------|----------|
| Silero `threshold` | implicit 0.5 | **0.42** |
| Silero `min_silence_ms` | 300 | **450** |
| Silero `speech_pad_ms` | (unset/30) | **90** |
| VAD `merge_gap_s` | 0.2 | **0.45** |
| Word silence eps | 0.25 s | **0.55 s** |
| ECAPA `batch_size` | 8 | **16** (length-sorted) |
| Clustering post | none | **MCS + opening absorb** |
| Tiny speakers | always `student` | may be **`unassigned`** |

ASR model remains `CohereLabs/cohere-transcribe-2.0-nano` with word alignment enabled.

## CLI (unchanged entrypoints)

```bash
classroom-analytics analyze AUDIO -o OUT --cpu-threads 4 --preload-models
classroom-analytics eval RESULT.json --labels-dir labels
```

See package `cli.py` for `--asr-mode`, `--speaker-count`, `--teacher-rule`.
