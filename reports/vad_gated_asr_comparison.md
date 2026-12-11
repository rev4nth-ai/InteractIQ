# Phase 2 — VAD-gated ASR experiment

**Status:** complete (default ASR mode unchanged)  
**Host:** Intel i5-12500H, ~16 GB RAM, torch `2.11.0+cpu`, CUDA off  
**Model:** Cohere Transcribe 2 Nano  
**Experimental flag:** `--asr-mode per_segment` (optional `--vad-pad-s`, default `0.15`)  
**Default:** `--asr-mode full_file` (unchanged)  
**Raw data:** `reports/vad_gated_asr_raw.json`  
**Tests:** `tests/test_vad_gated_asr.py` (11 cases; full suite 47 passed)

## What changed

Existing `transcribe_segments` was incomplete (slice + offset only). It now:

1. Pads VAD intervals (`pad_s`)
2. Clamps / drops empty & too-short slices
3. Merges padded overlaps (avoids double-ASR)
4. Restores word times to the original timeline
5. Dedupes near-duplicate boundary words
6. Returns empty transcript on empty VAD (no full-file fallback)

Wiring: `p1.run_p1(..., asr_mode=, vad_pad_s=)` and CLI `--asr-mode` / `--vad-pad-s`. Clustering / teacher ID untouched.

## 1. Baseline — full-waveform (`full_file`)

Warm in-process ASR (model already loaded; mean of 2 runs):

| Fixture | Dur | VAD segs | Speech ratio | ASR wall | ASR RTF | Words | Timestamps |
|---------|-----|----------|--------------|----------|---------|-------|------------|
| 30s EN | 30s | 2 | 0.76 | 129.4s | **4.31** | 82 | OK |
| 60s ZH* | 60s | 15 | 0.55 | 167.1s | **2.79** | 2 | OK |
| 40s | 40s | 7 | 0.36 | 295.3s | **7.39** | 294† | OK |

Full CLI `analyze` (cold process; includes model load + P2–P5):

| Fixture | Full wall | Full RTF | P1 RTF | Words |
|---------|-----------|----------|--------|-------|
| 30s | 81.7s | **2.72** | 2.39 | 82 |
| 60s | 172.2s | **2.87** | 2.67 | 2 |
| 40s | 250.5s | **6.27** | 6.05 | 294† |

\* Forced `--language en` on Mandarin audio (word alignment collapses).  
† Heavy looping hallucination (`"this is the,"` / `"I'm gonna stop"`).

Cold model load (once, before warm ASR suite): **13.5s**.

## 2. VAD-gated — experimental (`per_segment`, pad=0.15s)

Warm in-process ASR (same loaded model; mean of 2 runs):

| Fixture | Gated audio | ASR wall | ASR RTF | Words | Timestamps | Speedup vs full |
|---------|-------------|----------|---------|-------|------------|-----------------|
| 30s | 23.3s / 30s | 98.4s | **3.28** | 82 | OK | **1.32×** |
| 60s | 37.3s / 60s | 90.0s | **1.50** | 19 | OK | **1.86×** |
| 40s | 16.2s / 40s | 56.5s | **1.41** | 24 | OK | **5.23×** |

Full CLI `analyze`:

| Fixture | Full wall | Full RTF | P1 RTF | Words | Speedup vs full CLI |
|---------|-----------|----------|--------|-------|---------------------|
| 30s | 72.8s | **2.43** | 2.08 | 82 | 1.12× |
| 60s | 99.4s | **1.66** | 1.46 | 19 | 1.73× |
| 40s | 62.4s | **1.56** | 1.35 | 24 | 4.01× |

## 3. Performance comparison

- **Always faster** on these fixtures; largest gains when speech ratio is low (40s: ~36% speech → ~5× ASR wall).
- **RTF still &gt; 1** in every warm and CLI measurement. **Do not claim RTF &lt; 1.**
- Warm in-process walls were higher than same-day CLI P1 `asr_s` (machine load / thermal variance). Relative mode ranking is consistent: gated &lt; full.
- Extra per-segment generate calls add overhead; net win only when skipped silence outweighs that cost (true here when speech_ratio ≲ 0.8).

## 4. Transcript quality comparison

| Fixture | Full-file quality | VAD-gated quality |
|---------|-------------------|-------------------|
| 30s EN | Coherent phone dialogue; 82 words | Same word count; mostly same content; small substitutions (`what can I say?` → `we'll kind of say`, inserted `they`) |
| 60s ZH+en | One long Mandarin string collapsed to **2** timed words under `language=en` | Faster; **19** words; still wrong language setting; adds English interjections / profanity hallucinations |
| 40s | Catastrophic loop → **294** words | Much shorter (**24** words); stops some looping but text remains nonsensical / mixed-script |

Timestamp validity: all runs passed chronological / bounds checks after offset restore.

**Accuracy takeaway:** On clean English with high speech density, quality is close but not identical. On pathological / wrong-language clips, gated mode mainly **cuts runtime and hallucination length**; it is not a quality fix by itself.

## 5. Known limitations

1. Default remains full-file; gated path is opt-in only.  
2. One Cohere call per padded interval → many short segments can erase the silence-skipping win.  
3. Padding + merge can still leave edge artifacts; dedupe is heuristic (text + time tolerance).  
4. Empty VAD → empty transcript (intentional; no silent full-file fallback).  
5. Open fixtures are not classroom WAVs; mentor audio may differ.  
6. Unsupported-language tagging still post-hoc per stretch/word (same as full-file).  
7. Clustering / teacher ID not re-evaluated for gated vs full transcripts in this phase.

## 6. Recommendation

| Decision | Rationale |
|----------|-----------|
| **Keep `full_file` as default** | Stable baseline; quality on clean EN is slightly better / more familiar |
| **Keep `per_segment` experimental** | Clear speed win; useful when recordings have long silence; already CLI-exposed |
| **Do not flip default yet** | RTF still &gt; 1; quality deltas need classroom labeled WAVs |
| **Next experiment (if approved)** | Tune `vad_pad_s` / merge gaps; measure WER/DER on mentor labels; consider merging tiny VAD islands before ASR to cut call count |

### Suggested next measurement (optional)

Re-run both modes on one real classroom WAV with labels and report WER + RTF side-by-side before any default change.
