# Phase 9 — Full pipeline (preload, 8 threads, per_segment)

**Audio:** `data\raw\opensource_2spk_30s.wav` (30.0s)
**ASR mode:** per_segment · skip_asr=False
**CPU threads:** 8 · preload=True
**Pipeline RTF:** 3.473
**Peak RSS:** 1589 MB

## Stage timings (s)

| Stage | Seconds | Share |
|-------|--------:|------:|
| asr_s | 97.13 | 93.2% |
| load_s | 0.00 | 0.0% |
| p1_asr_s | 97.13 | 93.2% |
| p1_load_s | 0.00 | 0.0% |
| p1_total_s | 98.58 | 94.6% |
| p1_vad_s | 1.44 | 1.4% |
| p2_cluster_s | 0.04 | 0.0% |
| p2_embed_s | 5.56 | 5.3% |
| p2_timeline_s | 0.00 | 0.0% |
| p2_total_s | 5.61 | 5.4% |
| p2_windows_s | 0.00 | 0.0% |
| p3_s | 0.00 | 0.0% |
| p4_s | 0.00 | 0.0% |
| vad_s | 1.44 | 1.4% |

Raw JSON: `reports/phase9_performance_profile_per_segment.json`

Phase 7/8 baseline profile files are preserved unchanged.
