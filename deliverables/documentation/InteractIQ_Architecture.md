# InteractIQ — Architecture & Pipeline

**Product:** InteractIQ — Offline Classroom Talk-Time Analytics  
**Author:** Maddula Revanth Sri  
**Organization:** AI Ready School  
**Task:** BEA-473  
**Package:** `classroom_analytics` (`src/classroom_analytics/`)

This document describes the **final implemented** architecture. Claims map to source under `src/classroom_analytics/`.

---

## 1. Problem boundary

InteractIQ answers three classroom questions from a single mono 16 kHz WAV:

1. How much did the **teacher** talk?
2. How much did **students** talk?
3. How many **questions** did each side ask?

It does **not** claim NIST DER, broadcast-grade diarization, cloud ASR, GPU acceleration, or real-time factor &lt; 1 on 40-minute lessons.

---

## 2. High-level architecture

```mermaid
flowchart LR
  WAV[Mono 16 kHz WAV] --> CLI[classroom-analytics analyze]
  CLI --> P1[Load + VAD + ASR + speech recovery]
  P1 --> P2[Windows + ECAPA + cluster + timeline]
  P2 --> P3[Teacher / student roles]
  P3 --> P4[Word assign + questions + metrics]
  P4 --> P5[report.md / report.html]
  P4 --> JSON[result.json]
  JSON --> EVAL[classroom-analytics eval]
  EVAL --> SCORE[eval JSON / MD]
```

**Orchestrator:** `src/classroom_analytics/cli.py` → `analyze`  
**Thread policy:** `runtime.configure_cpu_threads` (CPU-only; GPU rejected)

---

## 3. Package map

| Module | Responsibility |
|--------|----------------|
| `cli.py` | Typer CLI: `version`, `analyze`, `eval` |
| `runtime.py` | BLAS / Torch thread caps |
| `audio.py` | WAV validate / load / optional resample |
| `constants.py` | Sample rate, ASR model IDs, language set |
| `language_tags.py` | Post-ASR script heuristics |
| `labels_io.py` | Ground-truth turns / questions / meta |
| `pipeline/p1.py` | VAD + ASR + speech recovery |
| `pipeline/p2.py` | Windows → embeddings → cluster → timeline |
| `pipeline/p3.py` | Teacher identification |
| `pipeline/p4.py` | Words + questions + metrics → `result.json` |
| `pipeline/vad.py` | Silero VAD |
| `pipeline/asr.py` | Cohere Transcribe 2 Nano / full |
| `pipeline/speech_recovery.py` | Post-ASR quiet-gap / ASR-word fill |
| `pipeline/windows.py` | Overlapping speech windows |
| `pipeline/embeddings.py` | SpeechBrain ECAPA |
| `pipeline/clustering.py` | Own average-linkage + MCS + peel gates |
| `pipeline/timeline.py` | `SPK_xx` segments |
| `pipeline/teacher.py` | T1 / T2 / T1+T2 role rules |
| `pipeline/word_assign.py` | Timestamp word→speaker |
| `pipeline/questions.py` | Text question heuristics |
| `pipeline/metrics.py` | Talk-time / silence / wait metrics |
| `pipeline/report.py` | One-page Markdown / HTML |
| `pipeline/eval_metrics.py` | DER-like, talk error, question F1 |

---

## 4. Execution order (confirmed)

Exact order in `cli.analyze` (default path, ASR enabled):

1. `runtime.configure_cpu_threads`
2. Optional preload: `embeddings.load_ecapa` → `asr.load_asr` → `asr.warmup_asr`
3. **Speech front-end** `p1.run_p1`
   - `audio.load_wav`
   - `vad.run_vad`
   - `asr.transcribe_waveform` or `asr.transcribe_segments`
   - `speech_recovery.recover_speech_segments`
   - Artifacts: `vad_segments.json`, `transcript.jsonl`, `p1_summary.json`
4. **Diarization** `p2.run_p2`
   - windows → ECAPA → cluster → timeline
   - Artifacts: `speakers.json`, `timeline.json`, `p2_summary.json`
5. **Roles** `p3.run_p3` → `teacher.identify_teacher` → `roles.json`
6. **Analytics** `p4.run_p4` → words → questions → metrics → `result.json`
7. **Report** `report.write_reports` → `report.md`, `report.html`

`--skip-asr` skips transcription but still runs VAD then diarization through reporting (debug path).

---

## 5. Stage contracts

### 5.1 Audio input

- **Required:** mono, 16 kHz WAV  
- **Optional:** `--force-resample`  
- **Source:** `audio.py`  
- **Constraint:** audio stays on the laptop at analyze time; never commit WAVs

### 5.2 VAD (`pipeline/vad.py`)

- Silero via `torch.hub` (`snakers4/silero-vad`)
- Defaults: speech threshold `0.42`, min speech 250 ms, min silence 450 ms, merge gap 0.45 s

### 5.3 ASR (`pipeline/asr.py`)

- Default: `CohereLabs/cohere-transcribe-2.0-nano`
- Optional full model via `--asr-model full`
- CPU only; word timestamps via `return_alignment_logits=True`
- Modes: `full_file` (default), `per_segment`, `auto`

### 5.4 Speech recovery (`pipeline/speech_recovery.py`)

Fills Silero misses using ASR word spans and quiet-gap energy islands, then feeds recovered intervals into windowing.

### 5.5 Embeddings & clustering

- Windows: 1.5 s / hop 0.75 s  
- ECAPA: `speechbrain/spkrec-ecapa-voxceleb`  
- Own average-linkage clustering, silhouette auto-K, MCS absorb, gated low-cosine peel  
- No pyannote / NeMo / WhisperX diarize

### 5.6 Teacher / student roles (`teacher.py`)

- T1 / T2 / T1+T2 heuristics (default CLI: `T1+T2`)  
- Non-opening tiny residual speakers map to **student** so interactive talk is not discarded

### 5.7 Words, questions, metrics

- Midpoint / overlap word assignment  
- Precision-oriented text question rules  
- Teacher/student/silence percentages; wait time; unanswered teacher questions

---

## 6. Offline execution model

| Step | Network |
|------|---------|
| First-time model download (HF / torch.hub) | May require internet |
| Subsequent `analyze` with warm cache | Local weights only — no cloud speech API |
| `eval` against labels | Offline |

`--device` must be `cpu`.

---

## 7. Outputs

Under `outputs/<recording_id>/`:

| Artifact | Contents |
|----------|----------|
| `vad_segments.json` | Speech intervals |
| `transcript.jsonl` | Words + timestamps |
| `speakers.json`, `timeline.json` | Clustering + `SPK_xx` segments |
| `roles.json` | Teacher / student map |
| `result.json` | Metrics + structured timeline |
| `report.md` / `report.html` | One-page human summary |

JSON schema file: `schemas/result.provisional.json` (provisional scoring shape).

---

## 8. What was delivered vs out of scope

| Item | Status |
|------|--------|
| Silero VAD + Cohere Nano + ECAPA + own clustering | **Delivered** |
| Speech recovery + peel gates | **Delivered** |
| Question text heuristics | **Delivered** |
| Offline eval vs labels | **Delivered** |
| Sustained RTF &lt; 1 on 40 min | **Not achieved** |
| Ready-made diarization stacks | Not used (disallowed) |
