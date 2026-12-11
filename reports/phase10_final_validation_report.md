# Phase 10 — Final Validation Report

**Branch:** `phase10-engineering-improvements`  
**Date:** 2026-12-10  
**ASR:** Cohere Transcribe 2 Nano (unchanged) · CPU only · no Whisper/pyannote/NeMo  

Phase 7/8/9 baselines were **not** overwritten.

---

## Stage 1 — Implementation review

See `reports/phase10_implementation_review.md`.

**Bugs found and fixed before expensive testing:**

1. MCS absorption merged distinct short students → gated by cosine ≥ 0.55 **or** mass ≤ 4 s.  
2. UPGMA tie-breaking non-deterministic → `sorted(active)`.  

UPGMA Lance–Williams verified against leaf-mean reference (exact merge order + label cuts).

---

## Stage 2–3 — Tests

| Suite | Result |
|-------|--------|
| Focused correctness (`test_phase10_correctness.py` + improvements) | Pass |
| Full `pytest` | **124 passed** |
| CLI smoke `opensource_2spk_30s.wav` → `outputs/phase10/smoke_30s/` | **exit 0**, 82 timestamped words |

---

## Stage 4 — Performance (30 s fixture)

Source: `reports/phase10_performance.json` (new paths only).

| Experiment | Wall | RTF | Notes |
|------------|-----:|----:|-------|
| Warm full_file ASR @ 4 thr | 65.4 s | **2.18** | timestamps OK |
| Warm per_segment ASR @ 8 thr | 135.1 s | 4.51 | VAD merged to 1 seg → little gain |
| Skip-ASR P2 (warm ECAPA) | 7.4 s | **0.247** | cluster 0.012 s |
| Full P1+P2 warm | 76.8 s | **2.56** | vs P8 4.94 / P9 warm ~4.17 |
| Cluster 300 windows | 1.46 s | — | UPGMA table helps |
| Peak RSS (Nano loaded) | ~1.6 GB | — | |

**CLI smoke (includes cold-ish first generate):** pipeline RTF **5.01**.

**RTF &lt; 1 for full transcription: not achieved.** ASR remains the bottleneck.

---

## Stage 5 — Accuracy (yt_rec_a/b/c vs frozen labels)

### Summary vs Phase 7 auto (immutable)

| Rec | Metric | P7 auto | P10 | Δ |
|-----|--------|--------:|----:|---|
| A | DER-like | 0.260 | **0.146** | better |
| A | Spk err | +1 | **0** | better |
| A | T talk \|err\| | 134.8 s | **65.0 s** | better |
| A | Q-T F1 | 0.273 | **0.500** | better |
| A | Frame-role agree | 0.761 (P9) | **0.861** | better |
| A | False student s | ~18.6 | **0.0** | better |
| A | Pipeline RTF | 4.73 | **7.95** | worse |
| B | DER-like | 0.326 | **0.271** | better |
| B | Spk err | −1 (2 vs 3) | −1 (2 vs 3) | same under-count |
| B | T talk \|err\| | 111.2 s | **83.1 s** | better |
| B | Q-T F1 | 0.643 | **0.654** | ≈ |
| B | Pred student talk | (had students) | **0** (+9.99 unassigned) | mixed |
| B | Pipeline RTF | 5.09 | **7.61** | worse |
| C | DER-like | 0.354 | **0.301** | better |
| C | Spk err | +1 | **0** | better |
| C | T talk \|err\| | 124.5 s | **44.7 s** | better |
| C | Q-T F1 | 0.074 | **0.200** | better |
| C | Q-S F1 | 0.571 | **0.667** | better |
| C | Pipeline RTF | 3.89 | **3.56** | slightly better |

DER-like = project frame score, collar 0.25 s; **not** NIST DER.

Artifacts: `outputs/phase10/yt_rec_*`, `results/phase10_yt_rec_*`, `reports/phase10_frame_agreement.json`.

### Interpretation

- **Accuracy:** Clear gains on A (bumper false-student eliminated, K correct, talk-time and DER improved) and C (speaker count, talk-time, question F1). B improves DER/talk-time but still under-clusters students (one tiny `unassigned` cluster).  
- **Speed:** Warm 30 s pipeline RTF improved vs P8/P9 micro profiles; sustained 600 s lecture RTF on A/B **regressed** (thermal/session variance + denser VAD → more windows/embed time). **Do not claim RTF&lt;1.**

---

## Remaining bottlenecks

1. **Cohere Nano HF `generate` + alignment on CPU** (still ~80%+ of wall when ASR on).  
2. ECAPA embed on hundreds of windows (A: ~1114 s embed in one long run).  
3. Mentor-gated faster ASR runtime still required for RTF&lt;1.  
4. Multi-student classroom under-clustering (B).

---

## Reproduce

```powershell
# Tests
.\.venv\Scripts\python.exe -m pytest -q

# Smoke
.\.venv\Scripts\python.exe -m classroom_analytics.cli analyze data\raw\opensource_2spk_30s.wav -o outputs\phase10\smoke_30s --recording-id smoke_30s --cpu-threads 4 --preload-models

# Perf (writes reports\phase10_performance.json)
.\.venv\Scripts\python.exe scripts\benchmark_phase10.py

# Accuracy (A/B/C) — hours
powershell -ExecutionPolicy Bypass -File scripts\run_phase10_accuracy.ps1
.\.venv\Scripts\python.exe scripts\phase10_frame_agreement.py
```

---

## Honest target status

| Target | Status |
|--------|--------|
| Useful accuracy improvements on classroom metrics | **Met on A and C; partial on B** |
| Maintain word timestamps | **Met** |
| 40 min audio &lt; 40 min wall (RTF&lt;1) | **Not met** — ASR + ECAPA still dominate |
