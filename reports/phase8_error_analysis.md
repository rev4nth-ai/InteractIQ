# Phase 8 — Error analysis (Phase 7 samples)

**Sources:** existing `data/raw/yt_rec_*.wav`, OCW-SRT labels, Phase 7 `result.json` / eval.  
**Annotation caveat:** labels are transcript-timed, not frame-perfect diarization.

| Recording | Failure | Root cause | Proposed correction | Validation |
|-----------|---------|------------|---------------------|------------|
| A | Spk count 2 vs GT 1 | Silhouette prefers split of instructor+noise/co-host | Hybrid threshold merge (prefer fewer K) | Unit blobs still K=2; full re-cluster pending |
| A | T talk −135 s | Miss component high (DER miss 0.22); VAD/ASR under-covers vs SRT | Improve VAD merge; not hide in metrics | Profile shows ASR dominates; miss is alignment/annotation too |
| A | Teacher Q F1 0.27 | Many FP from WH/aux on statements | Stricter sentence rules (Phase 8) | Rescore: P↑ but R↓ → F1 0.20 (tradeoff) |
| A/B | Student Q F1 0 | Few/no student words attributed in clip; GT sparse | Better diarization + student `?` rules | Still 0 after rescore (fn from labels) |
| B | Spk 2 vs GT 3 | Under-clustering audience turns | Threshold / min cluster size tune | Pending dedicated cluster bench |
| B | Teacher Q over-fire | Long teacher turns scored as questions | Sentence split + pedagogic gate | Rescore F1 **0.64→0.71** |
| C | Teacher Q F1 low | Role confusion / long monologue chunks | Sentence-level + role from map | Rescore T-F1 **0.07→0.25** (auto) |
| C | Student Q unstable | Approximate speaker alignment in GT | Manual verify subset | Unverified beyond SRT alignment |
| All | RTF 3.5–5.1 | Cohere Nano full-file CPU `generate` | Cannot magic RTF&lt;1 without model change; VAD-gated opt-in when speech sparse | Profile 30s: ASR **93%** of wall |

## Manual verification note

No frame-by-frame listening audit completed in this session beyond SRT/transcript cross-check. Items above marked where annotation uncertainty applies.
