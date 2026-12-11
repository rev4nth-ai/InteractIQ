# Phase 10 — Repository Architecture Audit

**Pipeline:** P1 VAD+ASR → P2 windows+ECAPA+clustering → P3 teacher → P4 assign/questions/metrics → P5 report  
**Package:** `src/classroom_analytics/`

---

## Execution flow (unchanged stages, improved internals)

1. `cli.analyze` → `configure_cpu_threads` → optional model preload  
2. `pipeline.p1.run_p1` → load WAV, Silero VAD, Cohere Nano ASR (+ word align)  
3. `pipeline.p2.run_p2` → windows, ECAPA, own AHC clustering, timeline  
4. `pipeline.p3.run_p3` → T1/T2 teacher ID  
5. `pipeline.p4.run_p4` → word assign, questions, metrics, `result.json`  
6. Report HTML/MD  

---

## Findings mapped to code

| Issue | Location | Phase 10 action |
|-------|----------|-----------------|
| Lecture speech → silence (miss) | `vad.py` defaults; `word_assign` eps 0.25 | Lower VAD thr + hysteresis; longer silence/merge; `silence_eps_s=0.55` |
| Bumper → fake student | `clustering.py` K=2; `teacher.py` early floor | MCS absorb + opening-outlier absorb; bumper lexicon skip; `unassigned` role |
| Slow AHC on many windows | `_average_linkage_merge_history` O(n³) leaf means | Lance–Williams UPGMA table updates |
| ECAPA pad waste / copies | `embeddings.py` | Length-sorted batches; skip redundant contiguous copies; batch 16 |
| Question FPs | `questions.py` | Conservative rules; relative/definitional rejects |
| ASR copies | `asr.py` | Reuse contiguous float32; keep alignment |
| Teacher = longest only risk | `teacher.py` | Continuity + bumper skip + confidence; not sole “biggest cluster” |

---

## Duplicate / retained work (intentional)

- In-process caches: Silero, ASR, ECAPA (Phase 8/9) — kept.  
- Preload before timed stages — kept.  
- Full-file ASR default — kept (approved).  

## Not changed (constraints)

- Default ASR model ID  
- No pyannote / NeMo / Whisper  
- Word timestamps still required  

---

## Pending validation (Stage 8–10 — not run in this implementation pass)

See `reports/phase10_pending_validation.md`.
