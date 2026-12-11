# Phase 10 — Open-Source Research Report

**Branch:** `phase10-engineering-improvements`  
**Constraint:** CPU-only, offline, Cohere Nano ASR unchanged, no Whisper/WhisperX/NeMo/pyannote diarization pipelines.

Research inspected **source algorithms**, not only READMEs. Integration of alternate ASR runtimes remains mentor-gated.

---

## A. Voice Activity Detection

| Project | License | Relevant technique | Compatible? |
|---------|---------|-------------------|-------------|
| [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT | Frame probs + hysteresis (`threshold` / `neg_threshold`), `min_silence_duration_ms`, `speech_pad_ms` | **Yes — already used** |
| WebRTC VAD | BSD-style | Aggressive/quality modes, fixed frames | Optional alternative; not adopted (Silero already CPU-light) |
| SpeechBrain VAD | Apache-2.0 | Neural VAD modules | Compatible but redundant with Silero |

**Adopted:** Keep Silero; expose hysteresis + classroom defaults (lower threshold, longer silence, speech pad, larger merge gap) to reduce false silence on continuous lectures ([utils_vad.py](https://github.com/snakers4/silero-vad/blob/master/src/silero_vad/utils_vad.py)).

---

## B. ASR / timestamps

| Project / stack | License | Technique | Compatible? |
|-----------------|---------|-----------|-------------|
| Cohere Transcribe 2 Nano via HF Transformers | Model + Apache-2.0 transformers | Seq2seq `generate` + alignment logits | **Approved default** |
| CTranslate2 / faster-whisper patterns | MIT | Weight conversion, beam cache, quantized decode | Study only; **Whisper weights prohibited**; GGUF/CTranslate for Nano = mentor experiment |
| ONNX Runtime | MIT | Graph opts, threading | Mentor experiment for Nano export |
| PyTorch CPU | BSD | `inference_mode`, contiguous tensors, thread caps | **Yes** |

**Adopted:** Contiguous-input skip-copy, explicit alignment-on generate kwargs, retain Phase 9 preload/thread knobs. **Not adopted:** alignment-off, model swap.

---

## C. Speaker embeddings

| Project | License | Technique | Compatible? |
|---------|---------|-----------|-------------|
| SpeechBrain ECAPA-TDNN | Apache-2.0 | `EncoderClassifier.encode_batch` | **Yes — already used** |
| Diarization literature (MCS / short filter) | papers | Drop/reassign short unstable embeddings | Algorithmic; no pyannote code |

**Adopted:** Length-sorted micro-batches (reduce pad waste / pad drift noted in SpeechBrain discussions), default batch 16, avoid redundant float32 copies.

---

## D. Clustering / diarization

| Source | Technique | Compatible? |
|--------|-----------|-------------|
| Our average-linkage AHC (existing) | Cosine average linkage + silhouette / sim-threshold hybrid | Keep |
| AHC + min-cluster-size (MCS) post-process ([VUT thesis](https://www.vut.cz/www_base/zav_prace_soubor_verejne.php?file_id=287637), VBx/AHC analyses) | Absorb small clusters into nearest large centroid | **Yes — own code** |
| Opening-segment outlier absorb | Bumper/channel intro → merge into dominant | **Yes — own code** |
| pyannote pipelines | End-to-end diarization | **Prohibited** |

---

## E. Teacher identification

| Idea | Source inspiration | Adopted? |
|------|-------------------|----------|
| Talk-share + early floor (T1) | Existing DESIGN | Extended |
| Lexicon / questions (T2) | Existing | Kept |
| Continuity (longest stretch) | Classroom interaction heuristics | **Yes** |
| Bumper lexicon skip for early floor | OCW/podcast patterns | **Yes** |
| Unassigned residual roles | Uncertainty handling | **Yes** |

---

## F. Question detection

| Idea | Adopted? |
|------|----------|
| Sentence-level scoring (Phase 8) | Kept |
| Reject incomplete tails / relative `which/who has` | **Yes** |
| Prefer `?` + WH/AUX / pedagogic; reject mid-clause fragments | **Yes** |
| External LLM classifier | **No** (offline constraint) |

---

## Mentor-gated (documented, not default)

- GGUF / `transcribe.cpp` / ONNX Nano with verified word timestamps  
- Any Whisper-family runtime  
- pyannote / NeMo diarization pipelines  
