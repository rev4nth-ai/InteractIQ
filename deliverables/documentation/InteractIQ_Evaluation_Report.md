# InteractIQ — Evaluation Report

**Author:** Maddula Revanth Sri  
**Product:** InteractIQ — Offline Classroom Talk-Time Analytics  
**Task:** BEA-473 · AI Ready School  

All numeric claims below come from the final evaluation artifacts for recordings A, B, and C. DER-like is a **frame-level collar metric**, not NIST DER.

---

## 1. Evaluation methodology

1. Run the full offline pipeline on labelled English classroom recordings A/B/C (600 s labelled window).  
2. Produce `result.json` with speaker timeline, roles, talk times, and questions.  
3. Score with `classroom-analytics eval` against ground-truth turns and questions.  
4. Collar default: **0.25 s**.

---

## 2. Test suite

| Check | Result |
|-------|--------|
| Full pytest suite | **134 passed in 3.45s** |

Coverage includes clustering, speech recovery, question detection, runtime, and pipeline correctness.

---

## 3. Final A/B/C results

Exact values from evaluation JSON:

| Metric | Recording A | Recording B | Recording C |
|--------|------------:|------------:|------------:|
| DER-like | 0.1456 | 0.2867 | 0.3002 |
| Speakers pred / gt | 1 / 1 | 2 / 3 | 2 / 2 |
| Teacher talk \|error\| (s) | 61.99 | 81.03 | 35.75 |
| Teacher Q F1 | 0.333 (P=1.0, R=0.2) | 0.810 | 0.333 |
| Student Q F1 | 0.0 (no GT) | 0.0 | 0.667 |

Rounded summary used in the product report: DER 0.146 / 0.287 / 0.300; teacher errors 62.0 / 81.0 / 35.8 s.

### Student talk recovery (Recording B)

From final `result.json` for Recording B:

- Predicted student speaker: **24.42 s** talk  
- Matches ground-truth S2 (~24.1 s) closely  
- Tiny GT S1 (~5 s) remains largely missing (quiet / SNR limits)

Recording A student talk remains **0** (single-speaker configuration preserved). Recording C student talk ≈ **21.8 s**.

---

## 4. What the final system improved

Compared with the previous baseline before speech recovery and precision question rules:

| Metric | A before → final | B before → final | C before → final |
|--------|-----------------:|-----------------:|-----------------:|
| Speakers | 1/1 → **1/1** | 2/3 → 2/3 | 2/2 → **2/2** |
| DER-like | 0.146 → **0.146** | 0.271 → 0.287 | 0.301 → **0.300** |
| Teacher \|err\| s | 65.0 → **62.0** | 83.1 → **81.0** | 44.7 → **35.8** |
| Student talk s | 0 → 0 | ~0 → **24.4** | ~23 → ~21.8 |
| Teacher Q F1 | 0.50 → 0.33† | 0.65 → **0.81** | 0.20 → **0.33** |
| Student Q F1 | — | 0 → 0 | 0.67 → **0.67** |

†Recording A ground-truth “questions” are often non-interrogative statements; the final detector prefers precision (P=1.0) over inflated recall.

**Main wins:** recovered student talk on B; lower teacher talk error on A and C; stronger teacher question F1 on B.  
**Tradeoffs kept visible:** B DER-like slightly higher; A question F1 lower by design.

---

## 5. Engineering delivered in the final build

1. **Speech recovery** after ASR — ASR-word pad + quiet-gap energy fill.  
2. **Gated peel** of low-cosine islands when a second speaker is missing.  
3. **Teacher residual → student** for non-opening tiny residuals.  
4. **Precision-oriented question detection**.  
5. ASR warmup / cache micro-optimizations (help cold start; do not solve RTF &lt; 1).

Root cause on B before recovery: Silero missed quiet far-field audience speech.

---

## 6. Performance

30 s open-fixture microbench on this laptop:

| Experiment | Wall (s) | RTF |
|------------|---------:|----:|
| Cold ASR load | 7.65 | — |
| Warmup ASR | 1.39 | excluded |
| Warm full-file ASR | 36.33 | **1.211** |
| Warm full pipeline (through clustering) | 76.57 | **2.552** |

Peak RSS ≈ 1674 MB on that microbench.

On sustained ~600 s classroom audio, earlier measured RTF values were much higher (A ≈ 7.95, C ≈ 3.11).  
**Not claimed:** RTF &lt; 1, or finishing 40 minutes of audio in under 40 minutes wall time under Nano + word timestamps.

---

## 7. Limitations (honest)

1. Quiet / far-field / overlapping student speech still fails when energy and ASR both miss it.  
2. Auto speaker-count can under-count (B: 2 vs GT 3).  
3. Question F1 depends on ground-truth span definitions and ASR punctuation.  
4. DER-like is for relative iteration — not NIST DER.  
5. CPU Nano generate+align dominates wall time.

---

## 8. Charts

- `assets/charts/phase11_der.png` — DER-like by recording  
- `assets/charts/phase11_teacher_talk_error.png` — teacher talk-time error  
- `assets/charts/phase11_question_f1.png` — question F1  
- `assets/charts/phase11_speaker_counts.png` — predicted vs ground-truth speakers  
- `assets/charts/phase10_vs_phase11.png` — previous baseline vs final system  
