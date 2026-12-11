# Phase 9 — Warm pipeline profile (preload+ASR warmup, 4 threads, full_file)

**Audio:** `data\raw\opensource_2spk_30s.wav` (30.0s)
**ASR mode:** full_file · skip_asr=False
**CPU threads:** 4 · preload=True
**Pipeline RTF:** 4.166
**Peak RSS:** 1610 MB

## Stage timings (s)

| Stage | Seconds | Share |
|-------|--------:|------:|
| asr_s | 118.68 | 95.0% |
| load_s | 0.00 | 0.0% |
| p1_asr_s | 118.68 | 95.0% |
| p1_load_s | 0.00 | 0.0% |
| p1_total_s | 119.41 | 95.5% |
| p1_vad_s | 0.73 | 0.6% |
| p2_cluster_s | 0.05 | 0.0% |
| p2_embed_s | 5.52 | 4.4% |
| p2_timeline_s | 0.00 | 0.0% |
| p2_total_s | 5.57 | 4.5% |
| p2_windows_s | 0.00 | 0.0% |
| p3_s | 0.00 | 0.0% |
| p4_s | 0.00 | 0.0% |
| vad_s | 0.73 | 0.6% |

Raw JSON: `reports/phase9_performance_profile.json`

Phase 7/8 baseline profile files are preserved unchanged.
