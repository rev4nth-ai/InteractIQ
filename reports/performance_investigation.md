# Phase 1 — CPU performance investigation (measure-only)

**Status:** complete (no pipeline code changes)  
**Host:** 12th Gen Intel Core i5-12500H (12P/E cores, 16 logical), ~16 GB RAM, Windows, torch `2.11.0+cpu`, CUDA unavailable  
**ASR:** `CohereLabs/cohere-transcribe-2.0-nano` forced CPU  
**Raw data:** `reports/performance_raw.json`  
**CLI artifacts:** `outputs/_bench/bench_opensource_*`

## Verdict

**RTF ≫ 1 on this machine.** Cohere Nano CPU ASR dominates wall time (~95%+ of P1). Warm weights do **not** bring ASR under realtime. Target **RTF &lt; 1 is not met** with the current path.

## How RTF is computed today

| Metric | Definition |
|--------|------------|
| P1 `realtime_factor` | `(wav_load + vad + asr_wall) / audio_duration_s` |
| P1 `load_s` | **WAV load only** (not model weights) |
| P1 `asr_s` | Includes **first-call `load_asr()`** + `processor.apply_transcription_request(full waveform)` + `model.generate(..., return_alignment_logits=True)` + decode/align |
| In-process ASR RTF | `asr_wall / duration` with model **already loaded** |

Path (confirmed in `pipeline/asr.py`): full mono waveform → Cohere processor (auto chunk ~35s) → single-request generate on CPU → word alignment. Batch size effectively 1.

## Measurements

### Model load (disk cache → RAM)

| | |
|--|--|
| `load_asr("nano")` | **~14 s** |
| Device | CPU only |

### In-process ASR (weights already in RAM; 3 runs)

| Fixture | Dur | Run1 RTF | Warm mean RTF | Words |
|---------|-----|----------|---------------|-------|
| `opensource_2spk_30s.wav` | 30s | 2.30 | **2.13** | 82 |
| `opensource_2spk_60s.wav` | 60s | 4.56 | **3.68**† | 2* |
| `opensource_3spk_40s.wav` | 40s | 5.55 | **5.54** | 294‡ |

\* Mandarin content forced with `--language en` → near-empty transcript; still pays generate cost.  
† 60s run3 was unusually fast (RTF 2.62); runs 1–2 stayed ~4.6–4.7.  
‡ Pathological looping hallucination (`"this is the,"` repeated).

Warm stays **well above 1×**; cold weight load (~14s) is not the main failure mode.

### Non-ASR stages (same process, after ASR)

| Fixture | VAD | Embed (ECAPA+windows) | Cluster |
|---------|-----|------------------------|---------|
| 30s | 1.85s | 28.7s | 0.24s |
| 60s | 1.11s | 4.8s | 0.07s |
| 40s | 0.57s | 2.0s | 0.01s |

First ECAPA load inflates the first embed timing. Still **≪ ASR**.

### Full CLI `analyze` (fresh process each file; exact wall)

| Fixture | Dur | `asr_s` | **P1 RTF** | **Full wall** | **Full RTF** | Words |
|---------|-----|---------|------------|---------------|--------------|-------|
| 30s | 30s | 122.6s | **4.11** | **145.6s** | **4.85** | 82 |
| 60s | 60s | 287.9s | **4.83** | **318.6s** | **5.31** | 2 |
| 40s | 40s | 541.6s | **13.59** | **564.2s** | **14.12** | 294‡ |

Observed CLI WorkingSet during analyze: **~1.0–1.1 GB** (bench ctypes RSS helper returned 0 on this host; values from `Get-Process`).

## Bottleneck ranking

1. **`model.generate` + Cohere processor on full waveform (CPU)** — primary; alone RTF 2.4–5+ (warm), higher when load included / pathological audio  
2. **ECAPA embed + first model load** — ~20–30s once per process  
3. **Silero VAD** — ~1–2s  
4. **Clustering / teacher / questions / report** — seconds

## Cold vs warm

| Phase | Cost | Notes |
|-------|------|-------|
| Weight load Nano | ~13s | Once per process; inside first `asr_s` for CLI |
| First vs second ASR (loaded) | ≈ same | Kernel warm-up negligible vs generate |
| Disk HF/torch hub | cache hit | Silero + Cohere weights cached; still need RAM load |

**Conclusion:** RTF failure is **steady-state CPU inference**, not cold start.

## Why RTF &lt; 1 fails (root causes)

1. Nano on this CPU is ~**2.4–5× realtime** even warm, on short clean fixtures.  
2. Pipeline feeds the **entire recording** into ASR (silence included); VAD is not used to gate ASR in default mode (`asr_mode` default is full-waveform).  
3. Alignment logits path (`return_alignment_logits=True`) adds work vs text-only ASR.  
4. Fixture sensitivity: wrong language / degenerate audio can push RTF to **10×+** without changing code.

## Optimization candidates (not applied — await approval)

Ordered by expected RTF impact vs risk:

1. **VAD-gated / per-segment ASR** (`asr_mode=per_segment` already stubbed in `p1.py`) — skip long silence; measure on classroom WAVs  
2. **Shorter explicit chunking + early stop** — if Cohere APIs allow; reduce pathological runaway decode  
3. **Torch perf knobs** — `torch.set_num_threads`, `inference_mode` (already), possible `torch.compile` / better oneDNN; validate numerically  
4. **Quantization / ONNX / OpenVINO** for Nano if quality holds and license OK  
5. **Defer ECAPA load** / share process across batch runs — helps multi-file wall, not single-file RTF much  
6. **Alternative smaller ASR** — only if brief still allows Cohere Transcribe 2 family constraints

## What this does *not* prove

- Mentor classroom WAVs (longer, noisier) — expect RTF **worse or similar**, not better  
- GPU path — disallowed for hand-in target  
- Quality vs speed tradeoffs after optimization

## Next step

**Do not change pipeline until you approve an optimization plan.** Recommended first experiment after approval: time `asr_mode=per_segment` vs full-waveform on the 30s fixture only (~3–5 min).
