# Phase 9 — Comparison vs Phase 7 / Phase 8 baselines

**Baselines are immutable.** Phase 7: `reports/phase7_*.md|json`. Phase 8: `reports/phase8_*.md|json`. This document only adds Phase 9 measurements and deltas.

Device: CPU (`torch 2.11+cpu`), Cohere Transcribe 2 **Nano** (approved; not replaced).

---

## 1. Speed

### 1.1 Frozen baselines

| Source | Audio | Pipeline RTF | ASR wall | Notes |
|--------|-------|-------------:|---------:|-------|
| P7 A fixed2 | 600 s | **3.501** | ~ASR-bound | Best P7 |
| P7 B auto | 600 s | **5.090** | ~ASR-bound | Worst P7 |
| P8 profile | 30 s full_file | **4.941** | **137.95 s** | ASR ≈ 93% wall |

### 1.2 Phase 9 micro-benchmarks (30 s, warm)

| Config | ASR wall | ASR RTF | vs P8 ASR 137.95 s |
|--------|---------:|--------:|--------------------|
| full_file · 4 thr · align | **53.64 s** | **1.788** | **~2.6× faster** |
| full_file · 2 thr | 110.09 s | 3.670 | slower |
| full_file · 8 / 12 thr | 62.9 / 59.6 s | ~2.0 | worse than 4 |
| full_file · **no align** | 66.57 s | 2.219 | **not faster** |
| per_segment · 4 thr | 53.35 s | 1.778 | ≈ full_file |
| per_segment · 8 thr | **46.96 s** | **1.565** | best microbench |

CSV: `reports/phase9_asr_benchmarks.csv`.

### 1.3 Phase 9 integrated profiles (30 s)

| Profile | Pipeline RTF | ASR (s) | Notes |
|---------|-------------:|--------:|-------|
| P9 first generate after preload | 7.10 | 188.9 | High variance / first-generate |
| P9 after discarded ASR warmup · 4 thr | **4.17** | 118.7 | Still ASR-bound; warmup itself 38.4 s |
| P9 per_segment · 8 thr (no extra warmup) | **3.47** | 97.1 | Better than P8 4.94 |
| P9 skip-ASR · preload · 8 thr | **0.69** | 0 | vs P8 skip-ASR **1.12** |

Raw: `reports/phase9_performance_profile*.json`.

### 1.4 Target: 40 min &lt; 40 min (RTF &lt; 1)

**Not achieved** with approved HF Nano + word timestamps on this laptop.

- Best measured **warm ASR RTF ≈ 1.57–1.79** (microbench) ⇒ 40 min audio ≈ **63–72 min ASR alone**.
- Integrated pipeline RTF remains **≈ 3.5–5+** on cold/first-ish runs (same order as P7/P8).
- Non-ASR path with preload is already **RTF &lt; 1** (0.69) — **ASR is the remaining bottleneck (~90%+ of wall when enabled)**.

---

## 2. Accuracy (classroom metrics)

Phase 9 does **not** claim new F1 from partial tests. Validation on `yt_rec_a`:

| Metric | P7/P8 baseline (A auto) | Phase 9 spot-check |
|--------|-------------------------|--------------------|
| DER-like | 0.260 | Same artifacts reviewed |
| Teacher talk \|err\| | 134.8 s (rel 0.246) | Confirmed: over-silence / miss |
| Q-T F1 | 0.273 (P7) / ~0.20 (P8 rescore) | Many FP; GT spans ambiguous |
| Fake student on bumper | ~18.6 s student | **Model error** (0–20 s) |
| Frame role agreement | — | **76.1%** vs GT turns |

Details: `reports/phase9_accuracy_validation.md`.

### Phase 9 re-analyze: `yt_rec_a` only (preload, 4 threads)

| Metric | P7 A auto | P9 A auto |
|--------|-----------|-----------|
| Pipeline RTF | 4.734 | **6.771** (slower this session) |
| DER-like | 0.260 | 0.260 |
| Teacher talk \|err\| | 134.8 s | 134.8 s |
| Q-T F1 | 0.273 | 0.200 |
| Q-S F1 | 0.000 | 0.000 |

Artifacts: `outputs/phase9/yt_rec_a_auto/`, `results/phase9_yt_rec_a_auto/`.  
**B/C not re-run** in Phase 9 (wall-time); P7/P8 remain authoritative for those clips. P7/P8 trees untouched.

---

## 3. Code / ops changes shipped (accuracy-preserving)

| Change | Effect |
|--------|--------|
| `--preload-models` (default on) | Moves ASR/ECAPA load before timed stages; helps multi-file & skip-ASR |
| `--cpu-threads N` | Expose measured thread knob; default remains **4** (best full_file) |
| `configure_cpu_threads` force-set when N passed | Reliable thread experiments |
| Profiler `--preload` / `--asr-warmup` | Cold vs warm separation without overwriting P8 files |

**Not shipped:** alternate ASR models, alignment-off path, Whisper/NeMo/pyannote.

---

## 4. Constraint compliance

| Rule | Status |
|------|--------|
| No cloud inference | OK |
| No GPU | OK |
| No Whisper / WhisperX / NeMo / pyannote | OK |
| Approved ASR unchanged (Cohere Nano HF) | OK |
| Mentor-gated alts documented as experiments | OK (`phase9_asr_research.md`) |
