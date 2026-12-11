# Phase 8 — Repository audit & Phase 7 baseline verification

**Date:** 2026-12-10  
**Repo:** `D:\aiready9-11`  
**Package:** `classroom-analytics`  
**Rule:** No Phase 7 measured numbers were altered.

## Phase 7 baseline (preserved)

From `reports/phase7_results.json` / `phase7_evaluation_summary.md` (CPU, full_file Nano, 600 s clips):

| Rec | Mode | RTF | DER-like* | T talk \|err\| | Q-T F1 | Q-S F1 |
|-----|------|-----|-----------|----------------|--------|--------|
| A | auto | 4.734 | 0.260 | 134.8s | 0.273 | 0.000 |
| A | fixed2 | 3.501 | 0.260 | 134.8s | 0.273 | 0.000 |
| B | auto | 5.090 | 0.326 | 111.2s | 0.643 | 0.000 |
| B | fixed2 | 4.641 | 0.326 | 111.2s | 0.643 | 0.000 |
| C | auto | 3.887 | 0.354 | 124.5s | 0.074 | 0.571 |
| C | fixed2 | 4.210 | 0.393 | 93.3s | 0.067 | 0.800 |

\*Project frame-based DER-like (collar 0.25 s) — **not** NIST DER.  
Labels: OCW transcript-derived (`annotator: OCW-SRT`); treat annotation error as a confounder.

### Baseline observations (verified)

- Best RTF 3.501 (A fixed2); worst 5.090 (B auto). **RTF ≫ 1.**
- A/B: auto vs fixed2 metrics **identical** (both land on K=2).
- Speaker-count errors: A +1 (pred 2 / gt 1), B −1 (2/3), C auto +1 (3/2).
- Student Q F1 = 0 on A/B; teacher Q precision weak (A over-fires).
- GT limitations: SRT timing ≠ frame-accurate diarization; C speaker tags partially hand-aligned.

## Execution flow (WAV → JSON)

```text
CLI analyze (cpu only)
  ├─ configure_cpu_threads (default min(4, logical))
  ├─ P1 run_p1
  │    load_wav → Silero VAD → ASR (full_file | per_segment)
  │    → vad_segments.json, transcript.jsonl, p1_summary.json
  ├─ P2 run_p2
  │    windows from VAD → ECAPA embed → own average-linkage cluster
  │    → speakers.json, timeline.json
  ├─ P3 run_p3
  │    T1/T2/T1+T2 teacher ID → roles.json
  ├─ P4 run_p4
  │    word_assign → questions → metrics → result.json
  └─ P5 report.md / report.html
CLI eval → DER-like, talk errors, question P/R/F1
```

## Module inventory

| Component | Implementation | CPU cost (Phase 1/7 evidence) | Accuracy issue | Proposed improvement |
|-----------|----------------|-------------------------------|----------------|----------------------|
| Audio I/O | `audio.py` soundfile + validate mono 16 kHz | Low | — | Avoid extra copies |
| VAD | `vad.py` Silero via torch.hub | Low (~1–2 s / 10 min) | Boundary miss → talk error | Cache model; optional ONNX later |
| ASR | `asr.py` Cohere Transcribe 2 Nano/full, transformers | **Dominant** (~95% wall) | Hallucination / Q punctuation | Warm reuse (done); VAD-gated opt-in; profile threads |
| Windows | `windows.py` | Low | Short windows weak embeds | Min duration filter (exists) |
| Embeddings | `embeddings.py` SpeechBrain ECAPA CPU, batch 8 | Medium (load once) | Short segments | Keep; raise min length if needed |
| Clustering | `clustering.py` own avg-linkage + silhouette K | Low–medium | **Unreliable auto-K** | Add similarity-threshold K (AHC-style) |
| Timeline | `timeline.py` | Low | Fragmentation | Optional temporal smooth |
| Teacher ID | `teacher.py` T1/T2 | Low | Talk-share bias if cluster wrong | Keep; fix upstream cluster |
| Word assign | `word_assign.py` midpoint | Low | Boundary errors | Collar-aware later |
| Questions | `questions.py` regex + `?` | Negligible | **High FP teacher; miss student** | Sentence split; stricter teacher; keep student `?` |
| Metrics/report | `metrics.py`, `report.py` | Low | — | — |
| Eval | `eval_metrics.py` | Low | DER-like ≠ NIST | Document only |
| Runtime | `runtime.py` thread cap | — | — | Sweep thread counts in profile |

## Duplicated / avoidable work found

1. **ASR full waveform** always transcribed including silence (default) — by design; `per_segment` exists but not default.
2. **Silero** reloaded via hub API each process (cached on disk, not module-global until Phase 8 fix).
3. **ECAPA / ASR** already process-cached — good.
4. **A1 auto≈fixed2** when silhouette picks K=2 — auto-K adds little on A/B.
5. Intermediate JSON writes every stage — small vs ASR; keep for debuggability.

## Constraint gate (reject list)

| Idea | Verdict |
|------|---------|
| pyannote / NeMo / WhisperX full diarization | **Rejected** |
| Cloud ASR | **Rejected** |
| sklearn AgglomerativeClustering dependency | Prefer keep own linkage; reuse **algorithm idea** (threshold cut) only |
| GPU | **Rejected** for product path |

## SCRIPTS.md

Missing in repo — will add in Phase 8 documenting CLI, prepare_audio, profiler, experiment runner.
