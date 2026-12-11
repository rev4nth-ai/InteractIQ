# Phase 10 — Research → Implementation Mapping

| Finding | Source | Proposed change | Compatibility | Implemented? |
|---------|--------|-----------------|---------------|--------------|
| Silero hysteresis + silence/pad knobs | silero-vad `get_speech_timestamps` (MIT) | Classroom defaults: thr 0.42, silence 450 ms, pad 90 ms, merge 0.45 s | Yes | **Yes** |
| Continuous lecture vs over-segmentation | Silero advanced usage / streaming guides | Longer `min_silence` + post-merge gap | Yes | **Yes** |
| AHC + min-cluster-size (MCS) | Diarization AHC literature (algorithmic) | `absorb_small_clusters` by speech mass | Yes (own code) | **Yes** |
| Opening bumper / channel outlier | Phase 9 accuracy validation | `absorb_opening_outlier_clusters` | Yes | **Yes** |
| UPGMA Lance–Williams updates | Classical hierarchical clustering | Faster `_average_linkage_merge_history` | Yes | **Yes** |
| Short/unstable embeddings | VBx/AHC filtering papers | Prefer MCS post-hoc over dropping students | Yes | **Yes** (via MCS) |
| ECAPA batch padding sensitivity | SpeechBrain discussions | Length-sorted batches; fewer copies | Yes | **Yes** |
| Bumper lexicon early-floor bias | Phase 9 OCW bumper case | Skip ~30 s early floor when bumper text seen | Yes | **Yes** |
| Uncertain residual speakers | Product/role design | `role=unassigned` for tiny share | Yes | **Yes** |
| Question fragment FPs | Phase 9 validation examples | Conservative `_is_question_utterance` | Yes | **Yes** |
| Word→silence in VAD gaps | Phase 9 teacher miss | Wider `silence_eps_s` (0.55) | Yes | **Yes** |
| ASR contiguous reuse | PyTorch CPU practice | Skip copy when already float32 C-contig | Yes | **Yes** |
| GGUF / ONNX / CTranslate Nano | Community ASR runtimes | Faster decode possible | Mentor approval | **No** (documented) |
| Whisper / pyannote / NeMo | Various | End-to-end ASR/diarization | **Prohibited** | **No** |
| Align T2 vs P4 question rules | [Pipeline audit](d9b5c483-fc62-408b-9d39-18abfc35d479) | `_is_question_text` → `_is_question_utterance` | Yes | **Yes** |
| Mode-aware CPU threads | Phase 9 benches + audit | 4 full_file / 8 per_segment defaults | Yes | **Yes** |
| `asr_mode=auto` by speech fraction | FAILURES §2 + audit | Sparse speech → per_segment | Yes | **Yes** |
| Timeline vote prealloc | Audit §3.2 | Pre-size vote matrix | Yes | **Yes** |

---

## Modified files (implementation)

- `src/classroom_analytics/pipeline/vad.py`
- `src/classroom_analytics/pipeline/clustering.py`
- `src/classroom_analytics/pipeline/embeddings.py`
- `src/classroom_analytics/pipeline/questions.py`
- `src/classroom_analytics/pipeline/teacher.py`
- `src/classroom_analytics/pipeline/word_assign.py`
- `src/classroom_analytics/pipeline/asr.py`
- `src/classroom_analytics/pipeline/p2.py`
- `src/classroom_analytics/pipeline/p3.py`
- `src/classroom_analytics/pipeline/metrics.py`
- `tests/test_phase10_improvements.py` (new)
- `tests/test_clustering.py` (method prefix assertion)

CLI preload / `--cpu-threads` from Phase 9 retained on this branch.
