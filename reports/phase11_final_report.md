# Phase 11 — Final Report: Student Diarization Recovery, ASR Optimization, Production Readiness

**Branch:** `phase11-student-diarization-asr`  
**Approved ASR (unchanged):** `CohereLabs/cohere-transcribe-2.0-nano`  
**Baselines preserved:** `reports/phase7_*`, `phase8_*`, `phase9_*`, `phase10_*`  
**Commit:** not created (await explicit instruction)

---

## 1. Recording B root cause

See [`phase11_recording_b_root_cause.md`](phase11_recording_b_root_cause.md).

**Primary failure:** Silero VAD misses quiet far-field audience (S2 coverage ~11.5%). Most student speech never enters embedding/clustering.

**Secondary:** Auto-K prefers 2; tiny residual was `unassigned` → student talk = 0.

**Not primary:** MCS over-absorb, bumper rules, or teacher-ID swallowing students.

---

## 2. Diarization architecture changes

| Change | Purpose | A/C protection |
|--------|---------|----------------|
| `speech_recovery.py` — ASR-word + quiet-gap energy fill after ASR | Recover audience gaps Silero missed | A: 0 words outside VAD → no change |
| `peel_low_cosine_islands` + silhouette / residual gates | Peel student islands only when second speaker missing | Absolute residual mass gate (`non_dom < 12s`); skips when substantial K=2 exists (C) |
| Teacher role: non-opening tiny residual → `student` | Stop zeroing interactive talk as `unassigned` | Opening-only residuals stay `unassigned` (bumper) |
| P1 hook: recovery after ASR, before P2 | Feed recovered segments to embeddings | Recovery stats logged; A unchanged |

**No dataset-specific hardcoding** of recording IDs.

---

## 3. ASR optimization findings

See also [`phase11_asr_optimization.md`](phase11_asr_optimization.md) and [`phase11_performance.json`](phase11_performance.json).

| Item | Result |
|------|--------|
| Model | Nano retained; timestamps kept (`return_alignment_logits=True`) |
| Warm full-file ASR RTF (30s) | **1.21** (P9 warm ~1.6–1.8) |
| Warm P1+P2 RTF (30s) | **2.55** (≈ P10 2.56) |
| `use_cache=True`, `requires_grad_(False)`, preload+warmup | Shipped; microbench only |
| Sustained 600s RTF&lt;1 | **Not achieved / not claimed** — ASR still ~83% of warm P1 wall |
| GGUF / ONNX / Whisper* | **Not adopted** — mentor approval required |

---

## 4. Question detection improvements

Stricter precision path in `questions.py`:

- Reject declarative WH (`what I want…`), bare tags (`ah?`), incomplete aux+subject
- Pedagogic lexicon alone no longer forces long statements to questions
- Allow pedagogic/WH with trailing comma when ASR drops `?`
- Keep uncertain / incomplete as non-questions

| Rec | P10 Q-T F1 | P11 Q-T F1 | P10 Q-S F1 | P11 Q-S F1 |
|-----|-----------:|-----------:|-----------:|-----------:|
| A | 0.50 | 0.33† | — | — |
| B | 0.65 | **0.81** | 0 | 0 |
| C | 0.20 | **0.33** | 0.67 | **0.67** |

†A GT spans are largely non-interrogative statements (Phase 9 annotation note). P11 prefers precision (P=1.0, 1 TP) over inflated recall.

---

## 5. Regression tests

```
134 passed (full suite) — reports/phase11_pytest.txt
```

New: `tests/test_phase11_speech_recovery.py`, `tests/test_phase11_questions.py`.

---

## 6. A/B/C accuracy vs frozen Phase 10

Eval artifacts: `results/phase11/{yt_rec_a,yt_rec_b,yt_rec_c}/`  
Outputs: `outputs/phase11/{rid}/` (P7–P10 trees untouched)

| Metric | A P10 | A P11 | B P10 | B P11 | C P10 | C P11 |
|--------|------:|------:|------:|------:|------:|------:|
| Speakers pred/gt | 1/1 | **1/1** | 2/3 | 2/3 | 2/2 | **2/2** |
| DER-like | 0.146 | **0.146** | 0.271 | 0.287 | 0.301 | **0.300** |
| Teacher \|err\| s | 65.0 | **62.0** | 83.1 | **81.0** | 44.7 | **35.8** |
| Student talk s | 0 | 0 | **~0** | **24.4** | ~23 | ~21.8 |
| Q-T F1 | 0.50 | 0.33 | 0.65 | **0.81** | 0.20 | **0.33** |
| Q-S F1 | — | — | 0 | 0 | 0.67 | **0.67** |

**B win:** student talk recovered (~24 s ≈ GT S2 24.1 s), mapped to S2. Tiny S1 (~5 s TTS) still largely missing (SNR / VAD physics). K remains 2 vs GT 3.

**A/C:** speaker counts and bumper/K=1 preserved; C talk-time improved; no peel oversplit.

*Note:* Diarization/metrics reuse Phase 10 ASR transcripts (fast recluster). Question rescoring uses current detector on those words.

---

## 7. CPU performance comparison

| Profile | P10 | P11 |
|---------|----:|----:|
| Warm full-file ASR RTF (30s) | ~1.6–2+ | **1.21** |
| Warm P1+P2 RTF (30s) | 2.56 | **2.55** |
| Sustained A 600s RTF | 7.95 | not re-run (no ASR swap) |

**40 min audio in &lt;40 min wall: not met** under approved Nano + word timestamps.

---

## 8. Remaining bottlenecks

1. **Cohere Nano CPU generate+align** (~RTF 1.2 warm ASR alone; dominates pipeline).
2. **ECAPA embedding** (~15–20% of warm P1+P2 on 30s; larger share on long audio).
3. **Far-field quiet audience** — energy/ASR recovery helps B’s audible S2; inaudible S1 remains.
4. **Question GT IoU** — long statement “questions” cap F1 on A.

---

## 9. Mentor approval requirements

To pursue RTF&lt;1 with timestamps:

1. Alternate local runtime (GGUF / `transcribe.cpp` / ONNX) **or** quantized Nano with validated alignment parity.
2. Optional: stronger VAD / denoiser for far-field (license + offline constraint check).
3. Optional: revisit question GT spans vs interrogative definition.

**Do not** swap in Whisper / WhisperX / NeMo / pyannote without explicit approval (already disallowed).

---

## 10. Git handoff

```text
Branch: phase11-student-diarization-asr
Do not commit unless instructed.

Key modified/added paths:
  src/classroom_analytics/pipeline/speech_recovery.py          (new)
  src/classroom_analytics/pipeline/clustering.py               (peel + gates)
  src/classroom_analytics/pipeline/teacher.py                  (residual→student)
  src/classroom_analytics/pipeline/p1.py                       (recovery hook)
  src/classroom_analytics/pipeline/questions.py                (precision)
  src/classroom_analytics/pipeline/asr.py                      (warmup, cache)
  src/classroom_analytics/cli.py                              (warmup on preload)
  tests/test_phase11_speech_recovery.py
  tests/test_phase11_questions.py
  scripts/phase11_recluster_from_existing.py
  scripts/phase11_rescore_questions.py
  scripts/benchmark_phase11.py
  reports/phase11_*.md, reports/phase11_performance.json, reports/phase11_pytest.txt
  outputs/phase11/, results/phase11/

Preserved: labels/*, reports/phase7–10_*, outputs/phase7–10_*
```

### Suggested commit message (when asked)

```
Phase 11: recover quiet student speech, gated peel, question precision, ASR warmup

Restore recording-B student talk via post-ASR VAD recovery and role policy
without regressing A (K=1) or C (K=2). Keep Cohere Nano; document RTF&lt;1 gate.
```
