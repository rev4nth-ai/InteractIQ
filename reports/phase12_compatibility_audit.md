# Phase 12 — Experiment A: Model Compatibility Audit

**Branch:** `phase12-asr-nano-vs-transcribe2`  
**Baseline:** Phase 11 stable path (Nano default)  
**Date:** 2026-12-11  
**Scope:** Compatibility only — **no A/B/C accuracy runs yet**

Models under comparison:

| Alias | Hugging Face ID | Claimed size |
|-------|-----------------|-------------:|
| Nano | `CohereLabs/cohere-transcribe-2.0-nano` | ~450M |
| Transcribe 2 | `CohereLabs/cohere-transcribe-2.0` | ~2B |

Raw probe: [`phase12_compatibility_audit_raw.json`](phase12_compatibility_audit_raw.json)

---

## 1. Verdict (short)

**API-compatible with the existing InteractIQ ASR path.** Nano and Transcribe 2 share the same `cohere_asr_v2` family, the same `CohereAsrV2Processor` surface, identical audio front-end settings, and the same generate + alignment-logits timestamp workflow.

**Do not treat them as drop-in identical at runtime.** Encoder/decoder depth and width differ; the alignment head’s `word_boundary_layer` differs; Transcribe 2 weight memory is ~4–5× Nano and is **not yet cached** on this machine. CPU RAM headroom is tight for a naive FP32 load of the 2B model.

**Gate for Experiments B–D:** proceed only after a short-clip smoke test that loads Transcribe 2 on CPU, returns word timestamps in the expected format, and records peak RSS — without touching Phase 11 defaults.

---

## 2. Architecture

| Field | Nano | Transcribe 2 | Match? |
|-------|-----:|-------------:|:------:|
| `architectures` | `CohereAsrV2ForConditionalGeneration` | same | yes |
| `model_type` | `cohere_asr_v2` | same | yes |
| Declared `dtype` | `bfloat16` | same | yes |
| Encoder hidden / layers | 768 / 24 | **1280 / 48** | **no** |
| Encoder intermediate | 2304 | **3840** | **no** |
| Mel bins / subsample | 128 / 8 | same | yes |
| Decoder hidden / layers | 1024 / 4 | 1024 / **8** | **partial** |
| Vocab size | 16384 | same | yes |
| Special token IDs (pad/bos/eos/decoder_start) | 2 / 4 / 3 / 13764 | same | yes |
| Align `word_timestamp_layer` | 8 | 8 | yes |
| Align `word_boundary_layer` | **18** | **24** | **no** |
| Align head hidden / vocab | 256 / 14965 | same | yes |
| Safetensors BF16 params | 456,018,823 | 2,147,302,279 | — |
| Approx weights BF16 / FP32 | 0.91 / 1.82 GB | **4.29 / 8.59 GB** | — |

Same family, different capacity. Alignment boundary head indexes a **deeper** encoder layer on Transcribe 2; that is carried in each checkpoint’s `alignment_head_config` and must not be hard-coded from Nano.

---

## 3. Tokenizer and processor

| Check | Result |
|-------|--------|
| Processor class | `CohereAsrV2Processor` for both |
| `apply_transcription_request` | present on both |
| `align_word_timestamps` | present on both |
| Feature extractor type | `CohereAsrFeatureExtractor` |
| Sample rate | 16 kHz both |
| Mel / STFT (`feature_size`, `n_fft`, `win_length`, `hop_length`) | identical |
| Chunking (`max_audio_clip_s=35`, `overlap_chunk_second=5`) | identical |
| Prompt slots (14 languages, `verbatim`/`clean`) | identical |
| Tokenizer length / bos / eos | 16384 / `<|startoftranscript|>` / `<|endoftext|>` |
| Silence preprocess input keys | `attention_mask`, `audio_chunk_index`, `decoder_input_ids`, `input_features` — **identical** |

**Conclusion:** preprocessor and tokenizer metadata match. The Phase 11 call pattern is valid for both **at the API level**.

---

## 4. Audio preprocessing (repo path)

Current `asr.py` / `p1.py` behavior relevant to both models:

1. Mono float32 waveform at `SAMPLE_RATE_HZ = 16000`
2. `processor.apply_transcription_request(audio, language=..., transcript_mode=...)`
3. `.to(device, dtype=model.dtype)`
4. Internal processor chunking (35 s clips, 5 s overlap) — **not** our VAD segmentation in the default `full_file` mode

No Nano-only audio quirks found in `processor_config.json`. Language set matches `SUPPORTED_ASR_LANGUAGES` in `constants.py`.

---

## 5. Generation and timestamps

Official Transcribe 2 card (same for Nano sibling):

```text
generate(**inputs, return_alignment_logits=True)
processor.align_word_timestamps(transcripts, alignment_logits, attention_mask, ...)
```

Repo already does this (Phase 11), plus `use_cache=True`.

| Item | Status |
|------|--------|
| `generation_config.json` | Identical structure (`max_length=512`, same special IDs) |
| Word timestamp resolution (card) | 10 ms |
| Timestamp format expected by repo | `chunks[].timestamp = (start_s, end_s)` |
| Word-level timestamps required | yes — must keep `return_alignment_logits=True` |

**Residual risk:** timestamp *quality* may differ because `word_boundary_layer` differs; that is an Experiment C measurement, not a load blocker.

---

## 6. Existing InteractIQ wiring

Already present (do not treat as new design):

```python
ASR_MODEL_IDS = {
    "nano": "CohereLabs/cohere-transcribe-2.0-nano",
    "full": "CohereLabs/cohere-transcribe-2.0",
}
```

CLI accepts `--asr-model nano|full`. Default remains **nano**.

`load_asr` uses `AutoModelForSpeechSeq2Seq.from_pretrained` + `AutoProcessor` — correct auto class per HF `transformersInfo` for both repos.

**Assumption that must not be made:** that Nano’s CPU memory profile and load dtype behave the same for 2B.

---

## 7. Host / memory (this machine)

| Item | Value |
|------|------:|
| Torch | 2.11.0+cpu (no CUDA) |
| transformers | 5.27.0 |
| RAM total / available (probe) | 16.8 / ~3.6 GB |
| Nano weights cached | yes |
| Transcribe 2 weights cached | **no** (processor/config downloaded during audit) |

**Implications:**

- BF16 weight footprint for 2B ≈ **4.3 GB**; FP32 ≈ **8.6 GB**, plus activations and chunk buffers.
- With ~3.6 GB free at probe time, a careless FP32 load can **OOM** unless other processes are closed and/or weights stay in a CPU-efficient dtype.
- Experiment B must log peak RSS and fail soft if load exceeds safe headroom — accuracy experiment still needs a successful offline CPU run.

Speed is **out of scope** for model selection, but wall-clock will be much higher for 2B; plan long jobs and separate output trees.

---

## 8. What can be reused unchanged vs what to watch

### Safe to reuse (API)

- `AsrSize` / `"full"` ID mapping  
- `apply_transcription_request` / `generate` / `decode` / `align_word_timestamps`  
- Language + `verbatim` transcript mode for A/B/C  
- Word dataclass and downstream consumers **if** timestamp schema matches (expected)

### Must not hard-code from Nano

- Encoder width/depth  
- `word_boundary_layer`  
- Memory / dtype assumptions  

### Likely experiment-only adjustments (before or during B)

1. Explicit `torch_dtype` policy on CPU for 2B (prefer bf16/fp16 if ops supported; else fp32 with clear RSS logging).  
2. Ensure single-model residency (unload Nano before loading 2B) to avoid double weight footprint.  
3. Download 2B weights into HF cache (~4+ GB) before timed accuracy runs.  
4. Write only under `outputs/phase12/nano/` and `outputs/phase12/transcribe2/`.

### Explicitly frozen for B–D (per Phase 12 brief)

- VAD, ECAPA, clustering, question detection, teacher rules  
- Phase 7–11 reports/outputs  

---

## 9. Compatibility checklist

| Requirement | Nano | Transcribe 2 |
|-------------|:----:|:------------:|
| Correct architecture family | pass | pass |
| Tokenizer compatible with repo | pass | pass |
| Audio preprocessing compatible | pass | pass |
| Generation config compatible | pass | pass |
| Alignment logits API | pass | pass |
| Word timestamp extraction API | pass | pass* |
| Timestamp format (schema) | known-good | expected same; **verify in smoke** |
| Offline CPU load | proven in P7–11 | **pending smoke** |
| Acceptable memory on this host | yes | **at risk — verify** |

\*API present; quality and schema to confirm on a short clip after weight download.

---

## 10. Decision for next experiments

| Step | Action |
|------|--------|
| **Now** | Compatibility audit complete — **stop before full A/B/C** |
| **Next (Experiment B prep)** | Download 2B weights; CPU smoke (≤30 s audio): load, generate+align, assert word timestamps, log peak RSS |
| **Then B** | Identical A/B/C audio → `outputs/phase12/nano/` vs `outputs/phase12/transcribe2/` (ASR-only) |
| **Then C–E** | WER / timestamp / pipeline eval; write `phase12_asr_comparison.md` + `.json` |
| **Default** | Keep Phase 11 Nano until mentor approves any change |

**Preliminary adoption stance (not final Exp E):** wiring is ready via `--asr-model full`, but **adoption is not justified until B–D show accuracy gains with valid timestamps and successful CPU memory behavior.**

---

## 11. Modified / new artifacts this stage

- Branch: `phase12-asr-nano-vs-transcribe2`
- `reports/phase12_compatibility_audit.md` (this file)
- `reports/phase12_compatibility_audit_raw.json`
- No pipeline code changes
- No commits
- Phase 7–11 outputs untouched
