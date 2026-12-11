# Phase 10 — Implementation Review (Stage 1)

Inspected actual source under `src/classroom_analytics/pipeline/`. Reports alone were not trusted.

## Verification checklist

| # | Concern | Verdict |
|---|---------|---------|
| 1 | Lance–Williams UPGMA | **Correct.** Matches leaf-mean reference histories and label cuts (`test_upgma_lance_williams_matches_leaf_mean_reference`). Tie-break now uses `sorted(active)`. |
| 2 | Cluster absorption vs genuine students | **Bug found & fixed.** First MCS version absorbed *all* small clusters. Now requires high cosine (≥0.55) **or** noise ≤4 s. Distinct short student preserved by test. |
| 3 | Opening-outlier scope | **OK.** Requires opening-heavy mass + small share; mid-recording small clusters kept (`test_opening_absorb_only_opening_heavy_small_share`). |
| 4 | VAD hysteresis / merge | **OK.** Silero `threshold`/`neg_threshold`/`speech_pad_ms`; post-merge keeps long gaps (`test_vad_merge_preserves_long_gap`). |
| 5 | Silence eps 0.55 | **OK for same-speaker gaps**; far gaps still UNKNOWN (`test_word_assign_*`). |
| 6 | ECAPA batch order | **OK.** Scatter by original index after length sort (`test_ecapa_batch_order_preserved_without_model`). |
| 7 | Question filtering | **OK.** Rejects incomplete/relative/definitional; keeps “What is…?” / “Ready?”. |
| 8 | Teacher confidence / unassigned | **OK for single-teacher + residual.** Still picks one teacher (by design); tiny share → `unassigned`. Multi-teacher classrooms remain a known limit. |
| 9 | ASR alignment | **OK.** `return_alignment_logits=True` mandatory; smoke run produced 82 timestamped words. |
| 10 | ASR mode auto | **OK.** Sparse → per_segment, dense → full_file. |

## Bugs fixed during review

1. **MCS over-absorption** — genuine short dissimilar students could be merged into the teacher. Fixed with cosine / noise gates.
2. **Non-deterministic UPGMA ties** — `list(active)` → `sorted(active)`.
3. Dead `generation_config` no-op block removed from `asr.py` (clarity only).

## Residual risks (not blocking)

- Aggressive VAD merge can collapse a 30 s fixture to **one** speech interval → `per_segment` offers little gain there (seen in Phase 10 perf).
- Teacher ID still forces exactly one teacher when two instructors share time.
- Peak RSS ~1.6 GB on 30 s with Nano loaded — expected for HF weights.
