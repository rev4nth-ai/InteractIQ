# Phase 8 — Performance profile

**Audio:** `data/raw/opensource_2spk_30s.wav` (30.0s)  
**ASR mode:** full_file · skip_asr=False  
**Pipeline RTF:** **4.941**  
**Peak RSS:** ~1588 MB  

RTF definition: `(load + vad + asr + p2 + p3 + p4) / audio_duration_s`

## Stage timings (s)

| Stage | Seconds | Share |
|-------|--------:|------:|
| load_s | 0.00 | ~0% |
| vad_s | 1.26 | 0.8% |
| asr_s | **137.95** | **93.1%** |
| p2_embed_s | 8.88 | 6.0% |
| p2_cluster_s | 0.11 | 0.1% |
| p3_s | 0.00 | ~0% |
| p4_s | 0.01 | ~0% |
| **stage_wall_s** | **148.22** | 100% |

## Skip-ASR companion

`reports/phase8_performance_profile_skip_asr.json`: wall ~33.7 s on same 30 s file (RTF ~1.12) — dominated by cold ECAPA load, not clustering.

## Conclusion

**ASR is the bottleneck.** Meeting RTF &lt; 1 for 40-minute audio with default full_file Cohere Nano on this CPU is not supported by current measurements. Non-ASR path is comparatively cheap after models are warm.

Raw JSON: `reports/phase8_performance_profile.json`
