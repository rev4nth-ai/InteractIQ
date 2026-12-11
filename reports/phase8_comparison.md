# Phase 8 — Comparison vs Phase 7 baseline

**Phase 7 numbers are frozen** in `reports/phase7_results.json`.  
Phase 8 question metrics below are from **re-scoring** frozen ASR/diarization outputs (`phase8_question_rescore.json`) — no fabricated scores.

## Speed (measured)

| Run | Duration | Pipeline RTF | ASR share |
|-----|----------|--------------|-----------|
| Phase 7 best (A fixed2, 600 s) | 600 s | **3.501** | ~ASR-bound |
| Phase 7 worst (B auto) | 600 s | **5.090** | ~ASR-bound |
| Phase 8 profile 30 s full_file | 30 s | **4.941** | ASR 138 s / 148 s ≈ **93%** |

**RTF &lt; 1 on 40 min:** **not achieved** on this laptop with default full_file Cohere Nano. Remaining bottleneck = ASR `model.generate` on CPU.

## Question detection (same diarization/ASR)

| Rec/mode | P7 Q-T F1 | P8 Q-T F1 | P7 Q-S F1 | P8 Q-S F1 |
|----------|-----------|-----------|-----------|-----------|
| A auto | 0.273 | 0.200 | 0.000 | 0.000 |
| B auto | 0.643 | **0.711** | 0.000 | 0.000 |
| C auto | 0.074 | **0.250** | 0.571 | 0.400 |
| C fixed2 | 0.067 | 0.200 | **0.800** | 0.667 |

**Decision:** Keep Phase 8 detector (better B precision/recall balance; fewer total FP on A: 14→4) despite A F1 dip from recall. Continue iterating.

## Diarization / talk-time

No full Phase 8 re-analyze of 600 s clips in this session (CPU wall ~4–5 h). Code changes landed:

- Stronger auto-K complexity penalty + similarity-threshold hybrid.
- Silero in-process cache.

Re-measure K/DER after next analyze batch; until then treat diarization gains as **code-complete, benchmark-pending**.

## Constraint compliance

No Whisper / pyannote / NeMo / cloud ASR / GPU path introduced.
