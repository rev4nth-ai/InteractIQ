# Phase 8 — Final report

## What was completed

1. **Repository audit** — `reports/phase8_repository_audit.md` (Phase 7 baseline verified, not overwritten).
2. **Open-source research** — `reports/phase8_open_source_research.md` (Silero, SpeechBrain AMI ideas, ONNX deferred, pyannote-metrics as eval reference only).
3. **Profiler** — `scripts/profile_pipeline.py` → `phase8_performance_profile.json/.md`.
4. **Implementations (real code):**
   - Silero VAD **in-process cache**
   - Clustering **similarity-threshold + silhouette hybrid** with stronger K penalty
   - Question detector **sentence-level**, stricter teacher, rhetorical filter
5. **Question re-score** on frozen Phase 7 outputs (measured).
6. **Tests:** **101 passed**.
7. Docs: `SCRIPTS.md`, experiment matrix/results, error analysis, comparison.

## Before vs after (honest)

| Metric | Phase 7 | Phase 8 (this session) |
|--------|---------|-------------------------|
| Best 10-min RTF | 3.501 | Not re-timed on 600 s (ASR-bound; 30 s profile RTF **4.94**) |
| RTF &lt; 1 @ 40 min | Not met | **Still not met** — ASR CPU bottleneck |
| B teacher Q F1 | 0.643 | **0.711** (rescore) |
| A teacher Q F1 | 0.273 | 0.200 (precision↑ FP↓, recall↓) |
| C teacher Q F1 | 0.074 | **0.250** (rescore) |
| DER / talk-time | Baseline | Unchanged until full re-analyze |

## Files changed / added

**Changed:** `vad.py`, `clustering.py`, `questions.py`  
**Added:** Phase 8 reports, `SCRIPTS.md`, `scripts/profile_pipeline.py`, `scripts/phase8_rescore_questions.py`  
**Deps:** `psutil` (profiler RSS)

## Remaining limitations

1. **ASR wall-time** prevents RTF&lt;1 with full_file Nano on this CPU.
2. Full 600 s Phase 8 re-analyze + diarization A/B re-eval **not run** this session (hours of CPU).
3. Student questions still fail when students are under-attributed in diarization/labels.
4. Transcript-derived GT remains a confounder.

## Recommended next CPU batch

```text
# After code pull — overnight
classroom-analytics analyze data/raw/yt_rec_a.wav -o outputs/phase8/yt_rec_a_auto ...
# ×3 recordings × auto/fixed2, then eval + finalize comparison
```

Optional experiment: `--asr-mode per_segment` on high-silence clips only (default stays `full_file`).
