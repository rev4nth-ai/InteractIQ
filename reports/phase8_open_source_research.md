# Phase 8 — Open-source research

**Date:** 2026-12-10  
**Policy:** Study algorithms; do **not** import prohibited diarization pipelines.

## Sources inspected

| Source | License / notes | What we take | What we reject |
|--------|-----------------|--------------|----------------|
| [Silero VAD](https://github.com/snakers4/silero-vad) | MIT | Torch/ONNX CPU VAD; speech timestamps; model caching | Nothing conflicting |
| [SpeechBrain](https://github.com/speechbrain/speechbrain) | Apache-2.0 | ECAPA encoder already used | Full AMI diarization recipe / sklearn AHC wrapper |
| [SpeechBrain AMI Diarization](https://github.com/speechbrain/speechbrain/tree/develop/recipes/AMI/Diarization) | Apache-2.0 | **Ideas:** cosine AHC, `distance_threshold` for unknown K, merge same-speaker adjacent segs, eigengap (optional later) | `do_AHC` calling sklearn; spectral clustering backends as drop-in |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | MIT | Future Silero ONNX EP + thread opts | Not required for ASR (Cohere stays transformers) |
| [pyannote-metrics](https://github.com/pyannote/pyannote-metrics) | MIT | Eval methodology reference (collar, DER components) | Not used as diarization; our DER-like stays project-specific |

## Key findings for our stack

### VAD (Silero)

- Official utils expose `get_speech_timestamps`; ONNX path exists for lighter CPU.
- Phase 8: **module-level cache** of hub model (immediate); ONNX deferred unless profile shows VAD ≫ few % of wall.

### Embeddings (ECAPA)

- SpeechBrain `EncoderClassifier.encode_batch` with `wav_lens` — already batched.
- AMI recipe uses ~1.5–3 s subsegments with overlap; our VAD windows differ but same embedding model is allowed.

### Clustering / speaker count

- AMI AHC with unknown K uses **distance_threshold** (cosine) rather than silhouette alone.
- Silhouette on short classroom clips over-fragments or under-fragments (Phase 7: A predicts 2 vs GT 1).
- **Decision:** add **threshold-cut** on our existing average-linkage dendrogram (`auto_threshold` / improve `auto`) — still **our** merge loop, no sklearn.

### ASR

- Cohere Transcribe 2 via transformers dominates RTF (Phase 1/7).
- No compatible offline Nano ONNX path verified in-repo.
- VAD-gated ASR (`per_segment`) already measured; helps when speech ratio low; **default remains full_file**.
- **Decision:** profile thread counts; keep warm in-process cache; do not claim RTF&lt;1 without measurement.

### Questions

- No mature classroom-specific OSS under our constraints; improve heuristics locally (sentence split, stricter teacher, preserve student `?`).

## Implementation decisions

1. Keep Silero + ECAPA + Cohere Nano + custom clustering.
2. Improve auto-K with similarity-threshold dendrogram cut + stronger complexity penalty.
3. Tighten question detector; evaluate vs Phase 7 labels without using labels at inference.
4. Build profiler + experiment matrix before claiming wins.
5. Reject pyannote/NeMo/WhisperX/cloud ASR.
