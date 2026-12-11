# Phase 9 — ASR Research: Why Cohere Transcribe 2 Nano Is Slow on CPU

**Date:** 2026-12-10  
**Constraint:** Offline CPU only. Approved ASR remains Cohere Transcribe 2 Nano. No Whisper / WhisperX / NeMo / pyannote. Alternatives documented as **experiments requiring mentor approval** only.  
**Baselines (immutable):** Phase 7 evaluation reports; Phase 8 `phase8_performance_profile.json` (30 s fixture: ASR **137.95 s**, pipeline RTF **4.94**, ASR ≈ **93.1%** of wall).

---

## 1. What we run today

| Item | Value |
|------|--------|
| Model | `CohereLabs/cohere-transcribe-2.0-nano` via Hugging Face `transformers` |
| Device | CPU (`torch 2.11+cpu`) |
| Default threads | `min(4, logical)` — Phase 8 used **4** on **16** logical CPUs |
| Generation | `model.generate(..., return_alignment_logits=True)` |
| Timestamps | `processor.align_word_timestamps(...)` — **required** for speaker assignment |
| Audio path | Default **full-file**; optional experimental **VAD-gated** `transcribe_segments` |
| Chunking | Processor-side (Cohere Nano typically ~35 s encoder windows) |

Code path: `src/classroom_analytics/pipeline/asr.py`.

---

## 2. Why Nano is slow on *this* stack (hypotheses → tests)

### 2.1 Autoregressive token generation (dominant)

Cohere Transcribe 2 is a **speech seq2seq** model: encoder over Mel features, then **decoder generate** token-by-token. On CPU, each decode step is serial matmul + attention. Wall time scales with **output token count**, not only audio seconds. Classroom lecture speech is dense → long transcripts → many decode steps.

### 2.2 Word-alignment logits (required cost)

Production calls `return_alignment_logits=True`. That materializes extra tensors used by `align_word_timestamps`. External community benches that claim **≫ realtime** Nano on strong CPUs often omit alignment or use alternate runtimes (GGUF / `transcribe.cpp`). Phase 9 measures **with vs without** alignment on the same 30 s fixture (diagnostic only; pipeline still needs timestamps).

### 2.3 Thread under-utilization vs oversubscription

Phase 8 capped at **4** threads while the host has **16** logical CPUs. Conservative caps avoid OpenMP/BLAS oversubscription, but may leave matmul throughput on the table. Phase 9 sweeps **2 / 4 / 8 / 12** threads with warm model reuse.

### 2.4 Attention / KV cache

`transformers` generate uses KV caching by default for decoder steps. Encoder attention over long Mel sequences remains heavy on CPU (no FlashAttention GPU path). Chunked encoder windows amortize length but add sequential generate passes for multi-chunk files.

### 2.5 Quantization / ONNX

| Path | Status |
|------|--------|
| Official HF float weights | What we ship |
| INT8 / bitsandbytes CPU | Not validated for this checkpoint; risk to timestamps |
| ONNX export | No mentor-approved ONNX Nano runtime in-repo; experiment only |
| GGUF + `transcribe.cpp` | Community reports much higher realtime factors; **mentor approval required** — not integrated |

### 2.6 Model init vs inference

Cold `from_pretrained` + first generate pads wall time. In-process `_processor` / `_model` cache already exists; Phase 9 measures cold load separately and warm mean of ≥2 runs.

### 2.7 VAD-gated ASR

Skipping silence can help **if** speech fraction ≪ 1 and per-segment overhead is low. On dense lecture audio (little silence), VAD-gated can be **slower** (many short generate calls + padding). Phase 8 VAD-gated report + Phase 9 re-measure.

### 2.8 Repeated silence / empty speech

Full-file mode still encodes near-silence Mel frames. VAD-gated skips them but pays per-interval generate + boundary dedupe.

---

## 3. External vs local reality check

Community notes (e.g. local Nano CPU benches) sometimes report **high realtime factors** on high-core machines **without** our exact stack (alignment on, HF generate, 4 threads). Phase 8 measured **RTF ≈ 4.6 for ASR alone** on 30 s — i.e. **far below realtime**. Phase 9 does not assume either story; it **benchmarks** this repository’s path.

---

## 4. Compatible alternatives (experiments only — not default)

| Candidate | Offline CPU | Mentorship | Notes |
|-----------|-------------|------------|-------|
| Cohere Nano + more threads | Yes | Allowed (config) | Same approved model |
| Cohere Nano − alignment | Yes | **Breaks** word times | Diagnostic only |
| Cohere Nano VAD-gated | Yes | Allowed (opt-in flag) | Accuracy/latency tradeoff |
| Cohere Full | Yes | Same family | Likely **slower** |
| GGUF / `transcribe.cpp` Nano | Yes | **Needs approval** | Different runtime; validate WER + timestamps |
| ONNX Runtime Nano | Maybe | **Needs approval** | Export + align fidelity unknown |
| Whisper / WhisperX / NeMo | — | **Prohibited** | Do not use |

**Rule:** Do not silently replace the approved ASR model. Ship only Nano HF path unless mentor signs off on an experiment promotion.

---

## 5. Embedding (ECAPA) side research

Phase 8 skip-ASR profile showed large **cold** `EncoderClassifier` load relative to warm encode. Mitigations under constraints:

- Keep process-level `_classifier` cache (already).
- **Eager preload** at CLI start (alongside ASR) so cold cost is paid once before timed stages / multi-file runs.
- Batch size / thread sweeps — measure, do not guess.
- Segment-length filter already drops &lt;0.5 s; changing thresholds needs accuracy check first.

---

## 6. Experiment plan → deliverables

Measured artifacts (this phase):

- `reports/phase9_asr_benchmarks.csv` — thread / mode / alignment / ECAPA cold-warm
- `reports/phase9_performance_profile.json` — full or skip-ASR profiles as run
- `reports/phase9_accuracy_validation.md` — hand-checked subset vs predictions
- `reports/phase9_comparison.md` / `phase9_final_report.md`

Success target: **40 min audio &lt; 40 min wall (RTF &lt; 1)** on ordinary CPU while preserving classroom metrics. If missed, name the remaining bottleneck with measured fractions.

---

## 7. Measured findings (Phase 9 micro-bench, 30 s fixture)

Source: `reports/phase9_asr_benchmarks.csv` (warm runs after discarded warmup; Cohere Nano + alignment unless noted).

| Experiment | Threads | Wall (s) | ASR RTF |
|------------|--------:|---------:|--------:|
| full_file + align | 2 | 110.09 | 3.670 |
| full_file + align | **4** | **53.64** | **1.788** |
| full_file + align | 8 | 62.91 | 2.097 |
| full_file + align | 12 | 59.61 | 1.987 |
| full_file **no** align | 4 | 66.57 | 2.219 |
| per_segment + align | 4 | 53.35 | 1.778 |
| per_segment + align | **8** | **46.96** | **1.565** |
| cold `load_asr` | 4 | 13.60 | — |
| ECAPA cold 3×2 s | 4 | 6.56 | — |
| ECAPA warm 3×2 s | 4 | 1.48 | — |

**Conclusions**

1. Phase 8’s **137.95 s** ASR on the same 30 s file was dominated by **cold / first-generate** behavior; warm Nano+align at 4 threads is **~2.6× faster** (53.6 s) but still **RTF ≈ 1.8**.
2. **4 threads** beats 2/8/12 for full_file on this 16-logical-CPU host (oversubscription beyond 4 hurts).
3. **Disabling alignment does not help** here (66.6 s &gt; 53.6 s); keep timestamps.
4. **VAD-gated** ≈ full_file at 4 threads; at **8 threads** gated wins slightly (RTF 1.57) on this speech-dense clip (~23/30 s speech).
5. ECAPA cold load ≈ **6.6 s**; warm encode is much cheaper — **eager preload** pays off for skip-ASR and multi-file sessions.
6. Still **below realtime**. Extrapolating warm ASR RTF ≈ 1.6–1.8 → **40 min audio needs ~64–72 min ASR alone** on this laptop with approved HF Nano. RTF &lt; 1 needs a mentor-approved faster runtime (e.g. GGUF/`transcribe.cpp`) or a different approved model.
