# Phase 9 — Final Report

**ASR bottleneck elimination, CPU optimization, ground-truth accuracy validation**  
**Date:** 2026-12-10  
**Repo:** `D:\aiready9-11`  
**Constraint stack:** Offline CPU · Cohere Transcribe 2 Nano (unchanged) · no Whisper/WhisperX/NeMo/pyannote/cloud/GPU  

Phase 7 and Phase 8 measured artifacts were **not overwritten**.

---

## Verdict

| Goal | Result |
|------|--------|
| Faster InteractIQ on ordinary CPU | **Partial:** warm microbench ASR RTF **1.57–1.79** vs Phase 8 coldish **~4.6**; skip-ASR with preload **RTF 0.69** vs P8 **1.12**. Sustained 600 s re-run did **not** beat Phase 7 RTF (see below). |
| Maintain / improve classroom metrics | **Maintained** on `yt_rec_a` (same DER-like / talk-time errors; question F1 aligned with Phase 8 detector). |
| **40 min audio &lt; 40 min wall (RTF &lt; 1)** | **Not achieved** with approved HF Nano + word timestamps. |

**Remaining bottleneck:** Cohere Nano `transformers` `generate` + alignment on CPU (~86–93% of pipeline wall when ASR is enabled).

---

## What was investigated

1. **Why Nano is slow:** autoregressive decode, Mel encoder cost, thread oversubscription, cold load vs warm generate, alignment logits, VAD-gated multi-call overhead.  
2. **Alternatives:** GGUF/`transcribe.cpp`, ONNX — documented as **mentor-gated experiments only**; not integrated.  
3. **ECAPA:** cold load ~6.6 s vs warm ~1.5 s (3×2 s clips); preload + batch ≥8.  
4. **Accuracy:** independent spot-check of `yt_rec_a` vs OCW-SRT labels (`phase9_accuracy_validation.md`).

---

## Measured evidence (no fabrication)

### Micro-ASR (30 s fixture) — `phase9_asr_benchmarks.csv`

| Config | Wall | RTF |
|--------|-----:|----:|
| Warm full_file · **4 threads** · align | 53.64 s | **1.788** |
| Warm per_segment · **8 threads** | 46.96 s | **1.565** |
| Phase 8 baseline ASR (same file) | 137.95 s | ~4.60 |

Best full_file thread count on this host: **4** (2/8/12 worse). Alignment-off was **not** faster.

### Profiles — `phase9_performance_profile*.json`

| Run | Pipeline RTF | Notes |
|-----|-------------:|-------|
| P8 full_file | 4.94 | Immutable baseline |
| P9 warm full_file (after warmup) | 4.17 | Still ASR-bound |
| P9 per_segment · 8 thr | 3.47 | Best integrated 30 s |
| P9 skip-ASR · preload · 8 thr | **0.69** | Non-ASR path already &lt; realtime |

### Phase 7 recording re-run — `yt_rec_a` only

| | Phase 7 A auto | Phase 9 A auto (preload, 4 thr) |
|--|----------------|----------------------------------|
| Pipeline RTF | **4.734** | **6.771** |
| ASR wall | ~2696 s | **3481 s** |
| DER-like | 0.260 | **0.260** |
| Teacher talk \|err\| | 134.8 s | **134.8 s** |
| Q-T F1 | 0.273 | **0.200** (Phase 8 question path) |
| Peak RSS (30 s profile) | ~1.6 GB | ~1.6 GB |

Outputs: `outputs/phase9/yt_rec_a_auto/` · eval: `results/phase9_yt_rec_a_auto/`.  
**B/C were not re-analyzed in Phase 9** (multi-hour CPU); P7/P8 remain the authoritative A/B/C scoreboard. The A re-run shows **accuracy parity** and that **sustained Nano ASR can be slower than a prior session** (thermal / variance) — do not treat microbench RTF 1.6 as guaranteed for 40 min lectures without a cooler/faster runtime.

Extrapolating **best warm microbench ASR RTF 1.57**: 40 min ≈ **63 min ASR alone** → target missed even in the optimistic bench.

---

## Accuracy validation summary

- Teacher under-count and silence miss are **model** errors (not GT ambiguity).  
- ~18 s “student” at 0–20 s is **OCW bumper** mis-role (**model**).  
- Many predicted “questions” are non-interrogatives; several GT question spans are long statements → **annotation uncertainty caps F1**.  
- Early ASR text is intelligible; word timestamps present.

---

## Code shipped

- CLI `--preload-models` (default on) and `--cpu-threads`.  
- Runtime: explicit thread env force-set when overridden.  
- Profiler: `--preload`, `--asr-warmup`, Phase 9 output paths (does not clobber Phase 8 baselines).  
- Scripts: `scripts/benchmark_phase9_asr.py`, `scripts/phase9_accuracy_spotcheck.py`.

**Default ASR model unchanged.**

---

## Why RTF &lt; 1 failed (exact)

1. Approved stack = HF `AutoModelForSpeechSeq2Seq.generate` on CPU with `return_alignment_logits=True`.  
2. Even best measured warm ASR RTF ≈ **1.6** on 30 s ⇒ mathematically below realtime for long files.  
3. Full 600 s run spent **3481 / 4063 ≈ 85.7%** of wall in ASR; P2 was secondary (~14%).  
4. Threading alone cannot reach RTF &lt; 1 (4 is already near-optimal for full_file).  
5. VAD-gated helps only modestly when speech fraction is high.  
6. Faster paths (GGUF / `transcribe.cpp` / ONNX / other models) need **mentor approval** and timestamp validation.

---

## Next engineering bottleneck (ordered)

1. **Mentor-approved faster Nano runtime** with word times (primary).  
2. Sustained-load / thermal characterization (session variance).  
3. Diarization miss / bumper role (accuracy, not RTF).  
4. Question heuristics vs cleaner GT interrogatives.

---

## Deliverable index

| File | Role |
|------|------|
| `reports/phase9_asr_research.md` | Architecture / constraint research + measured conclusions |
| `reports/phase9_asr_benchmarks.csv` | Thread / mode / align / ECAPA benches |
| `reports/phase9_asr_benchmark_raw.json` | Raw bench payload |
| `reports/phase9_performance_profile.json` | Canonical warm full_file profile |
| `reports/phase9_performance_profile_*.json` | Skip-ASR, per_segment, first-generate variants |
| `reports/phase9_accuracy_validation.md` | Hand-checked subset |
| `reports/phase9_comparison.md` | vs P7/P8 |
| `reports/phase9_final_report.md` | This file |
