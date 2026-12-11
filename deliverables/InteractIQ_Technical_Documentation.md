# InteractIQ — Technical Design & Implementation Report

**Project:** InteractIQ · Offline Classroom Talk-Time Analytics  
**Program:** AI Ready School · BEA-473  
**Mentor:** Vardhan  
**Repository:** `aiready9-11`  
**Stable evaluation baseline:** Phase 11  

---

## 1. Executive Summary

InteractIQ processes classroom WAV recordings locally on CPU and produces talk-time analytics: who spoke, for how long, and which utterances are questions. The default ASR path is Cohere Transcribe 2 Nano with word-level timestamps. Diarization uses Silero VAD, SpeechBrain ECAPA embeddings, and custom agglomerative clustering with teacher/student role rules.

I evaluated three labelled clips (`yt_rec_a`, `yt_rec_b`, `yt_rec_c`). Phase 11 recovered student talk on interactive recording B (24.4 s) while preserving recording A’s single-speaker correction and recording C’s two-speaker classification. The automated suite reports **134 passed**. Sustained real-time factor below 1.0 is **not** achieved on the approved Nano + timestamp stack.

## 2. Problem Statement

Classroom audio mixes teacher explanations, student responses, quiet far-field audience speech, questions, and silence. Manual interaction coding is slow. InteractIQ automates local measurement without calling a cloud speech API at analysis time once models are cached.

## 3. Objectives

- Measure teacher/student talk time from mono 16 kHz WAV.
- Estimate speakers and roles without WhisperX / pyannote / NeMo diarization stacks.
- Preserve word-level timestamps.
- Remain offline and CPU-compatible after cache warmup.
- Emit JSON + one-page reports for mentor review.

## 4–5. Requirements

**Functional:** WAV load, VAD, ASR+timestamps, embeddings, clustering, teacher ID, word assignment, questions, metrics, CLI, reports, eval.

**Non-functional:** CPU-only; offline after cache; privacy-preserving local inference; reproducible evaluation against frozen labels; no disallowed ASR/diarization stacks.

## 6. System Architecture (implemented order)

```
WAV load (audio.py)
  → Silero VAD (vad.py)
  → Cohere Nano ASR full_file default (asr.py)
  → Speech recovery (speech_recovery.py)          # Phase 11
  → ECAPA windows/embeddings (windows.py, embeddings.py)
  → Clustering + MCS (+ gated peel) (clustering.py)
  → Teacher/student roles (teacher.py / p3.py)
  → Word-to-speaker assignment (word_assign.py)
  → Question detection (questions.py)
  → Metrics + result.json (metrics.py / p4.py)
  → report.md / report.html (report.py)
```

CLI orchestration: `classroom-analytics analyze` runs P1→P2→P3→P4 then writes reports.

## 7. Repository Structure

| Path | Responsibility |
|------|----------------|
| `src/classroom_analytics/cli.py` | Typer CLI (`analyze`, `eval`, `version`) |
| `src/classroom_analytics/audio.py` | WAV load / resample / mono |
| `src/classroom_analytics/runtime.py` | CPU thread caps |
| `src/classroom_analytics/pipeline/p1.py` | VAD + ASR + speech recovery |
| `.../p2.py` | Embeddings + clustering + timeline |
| `.../p3.py` | Role decision wrapper |
| `.../p4.py` | Words, questions, metrics, result.json |
| `tests/` | Unit / regression tests |
| `reports/phase7–11_*` | Frozen engineering reports |
| `labels/` | Ground-truth turns/questions |
| `outputs/`, `results/` | Run artifacts and eval tables |

## 8. Technology Stack

| Layer | Choice | Classification |
|-------|--------|----------------|
| VAD | Silero | Implemented / tested |
| ASR (default) | Cohere Transcribe 2 Nano | Implemented / tested |
| ASR (wired) | Cohere Transcribe 2 (2B) | Experimental / not default |
| Embeddings | SpeechBrain ECAPA-TDNN | Implemented / tested |
| Clustering | Custom UPGMA + silhouette + MCS | Implemented / tested |
| Questions | Rule-based text | Implemented / tested |
| per_segment ASR | VAD-gated | Experimental opt-in |

## 9–19. Component Notes

### Audio preprocessing (`audio.py`)
Loads WAV, mono mixdown, 16 kHz resample. Output feeds all downstream stages.

### VAD (`vad.py`)
Silero intervals drive embedding windows and optional `per_segment` ASR. Default ASR still uses the full waveform.

### ASR + alignment (`asr.py`)
`generate(..., return_alignment_logits=True)` + `align_word_timestamps`. Words carry `start_s`, `end_s`, language tags. Warmup/`use_cache` are Phase 11 optimizations; timestamps are mandatory.

### Embeddings (`embeddings.py`)
ECAPA-TDNN on RMS-filtered windows.

### Clustering (`clustering.py`)
Average-linkage cosine clustering, silhouette/threshold K, MCS absorb, opening bumper absorb, gated peel when a substantial second speaker is missing.

### Teacher ID (`teacher.py`)
T1/T2 evidence rules. Opening-only tiny residuals may be `unassigned`. Non-opening small residuals → `student` (Phase 11).

### Speech recovery (`speech_recovery.py`)
Post-ASR: word-gap fill + quiet energy islands. Critical for recording B audience speech; recording A unchanged (0 words outside VAD).

### Word assignment (`word_assign.py`)
Overlaps words with speaker segments and roles.

### Questions (`questions.py`)
Conservative heuristics; rejects declarative WH, bare tags, incomplete fragments.

### Metrics / reports (`metrics.py`, `p4.py`, `report.py`)
Talk-time, silence, question counts, JSON + markdown/HTML one-pager.

## 20. Output Formats

`result.json`, `transcript.jsonl`, `vad_segments.json`, `roles.json`, `speakers.json`, `timeline.json`, `report.md`, `report.html`.

## 21. CLI

```bash
classroom-analytics analyze data/raw/lesson.wav -o outputs --device cpu --asr-model nano --language en
classroom-analytics eval outputs/.../result.json --labels-dir labels --out-dir results/...
```

## 22. Testing

Phase 11: **134 passed** (`reports/phase11_pytest.txt`).

## 23. Phase 11 Evaluation (verified)

| Rec | DER-like | Teacher \|err\| | Student talk | K pred/gt | Q-T F1 | Q-S F1 |
|-----|---------:|----------------:|-------------:|----------:|-------:|-------:|
| A | 0.146 | 62.0 s | 0 | 1/1 | 0.33 | — |
| B | 0.287 | 81.0 s | **24.4 s** | 2/3 | **0.81** | 0 |
| C | 0.300 | **35.8 s** | ~21.8 s | 2/2 | 0.33 | **0.67** |

Sources: `results/phase11/*/yt_rec_*_eval.json`, `reports/phase11_final_report.md`. DER-like ≠ NIST DER.

## 24. Performance

Warm 30 s (`phase11_performance.json`): ASR RTF ≈ 1.21; P1+P2 RTF ≈ 2.55. Sustained RTF&lt;1 not achieved.

## 25. Privacy

Local weights after cache; CPU forced; do not upload private classroom audio to cloud generation tools for demos.

## 26–28. Limitations / Future / Classification

See PDF twin for full tables. Key gaps: far-field SNR, question GT annotation ceiling, RTF&lt;1 requires mentor-approved ASR runtime changes. Transcribe 2 (2B) accuracy experiment is Phase 12 (compatibility audited; full A/B/C pending).

## 29. Conclusion

InteractIQ is a complete offline classroom talk-time analytics implementation with Phase 11 evidence for student-speech recovery on interactive audio and preserved accuracy on A/C, suitable for mentor review with transparent performance limits.
