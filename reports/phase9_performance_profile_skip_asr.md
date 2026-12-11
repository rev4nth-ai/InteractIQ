# Phase 9 — Skip-ASR profile (preload + 8 threads)

**Audio:** `data\raw\opensource_2spk_30s.wav` (30.0s)
**ASR mode:** full_file · skip_asr=True
**CPU threads:** 8 · preload=True
**Pipeline RTF:** 0.694
**Peak RSS:** 538 MB

## Stage timings (s)

| Stage | Seconds | Share |
|-------|--------:|------:|
| asr_s | 0.00 | 0.0% |
| load_s | 0.00 | 0.0% |
| p2_cluster_s | 0.13 | 0.6% |
| p2_embed_s | 18.92 | 90.8% |
| p2_timeline_s | 0.00 | 0.0% |
| p2_total_s | 19.05 | 91.5% |
| p2_windows_s | 0.00 | 0.0% |
| p3_s | 0.00 | 0.0% |
| p4_s | 0.00 | 0.0% |
| vad_s | 1.77 | 8.5% |

Raw JSON: `reports/phase9_performance_profile_skip_asr.json`

Phase 7/8 baseline profile files are preserved unchanged.
