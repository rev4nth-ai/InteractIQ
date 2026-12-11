# Phase 10 — Pending Validation (Stages 8–10)

Per master prompt: **do not** run the expensive benchmark/accuracy campaign until implementation is complete and stable. This checklist is the deferred campaign.

## Unit / integration (lightweight — partially done)

- [x] `tests/test_phase10_improvements.py`
- [x] `tests/test_clustering.py` / `test_p4.py` / `test_teacher.py`
- [ ] Full `pytest` suite
- [ ] CLI smoke on short fixture (`opensource_2spk_30s.wav`) — import/analyze only when starting Stage 8

## Performance (Stage 10 only)

- [ ] Cold vs warm 30 s profile → `phase10_performance_*.json` (do not overwrite Phase 8/9)
- [ ] ASR RTF full_file @ 4 threads (compare to Phase 9 microbench, do not claim win without measure)
- [ ] P2 embed + cluster wall on 600 s (expect cluster speedup from UPGMA table)
- [ ] Peak RSS
- [ ] yt_rec_a/b/c pipeline RTF when feasible

## Accuracy (Stage 10 only)

- [ ] Re-eval yt_rec_a/b/c vs frozen labels → `results/phase10_*`
- [ ] Frame-role agreement / DER-like / talk-time errors
- [ ] Bumper false-student check on A
- [ ] Question P/R/F1 with annotation-uncertainty notes
- [ ] Compare to immutable Phase 7/8/9 baselines in a new comparison doc only

## Explicit non-goals until mentor approval

- [ ] GGUF/ONNX/CTranslate Nano default swap
- [ ] Any Whisper / pyannote / NeMo path
