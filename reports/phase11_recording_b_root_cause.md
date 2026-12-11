# Phase 11 — Recording B Root-Cause Diagnosis

**Recording:** `yt_rec_b` (MIT 6.003 interactive clip)  
**GT:** T + S1 (`COMPUTER-GENERATED SPEECH`) + S2 (`AUDIENCE`)  
**Phase 10 pred:** K=2, teacher ~326 s, **unassigned ~10 s**, **student talk = 0**  
**Method:** Inspect Phase 10 artifacts + waveform RMS + VAD config sweep. **No code changes in this stage.**

---

## 1. What the ground truth looks like

| Label | Turns | Total speech | Typical duration |
|-------|------:|-------------:|------------------|
| T | 25 | 408.8 s | median ~11 s |
| S2 (AUDIENCE) | 11 | **24.1 s** | median ~2.3 s, mostly &lt; 3 s |
| S1 (TTS) | 3 | **5.1 s** | ~1.6–1.8 s |
| silence | 13 | 162.1 s | — |

Students are **short, sparse, interactive turns** — not a second continuous lecturer.

---

## 2. Primary failure: VAD misses quiet student speech

| Label | VAD coverage (Phase 10 defaults) |
|-------|----------------------------------:|
| S1 | **35.5%** (1.8 / 5.1 s) |
| S2 | **11.5%** (2.8 / 24.1 s) |
| T | 78.5% (321 / 409 s) |

Where GT student speech landed in Phase 10 predictions:

| Label | → teacher | → unassigned | → silence/other |
|-------|----------:|-------------:|----------------:|
| S1 | 0.2 s | 1.6 s | **3.3 s** |
| S2 | 2.3 s | 0.0 s | **21.8 s** |

**Conclusion:** The third speaker is not mainly “merged by MCS.” Most audience speech never enters the embedding pipeline because Silero never marks it as speech.

### Why VAD fails

Audience / far-field turns are extremely quiet vs the lecture:

- Global RMS ≈ **0.037**
- Many S2 turns RMS ≈ **0.0008–0.003** (≈10–40× quieter)
- S1 also weak (≈0.001–0.012)

Config sweep (diagnostic only):

| Config | S2 cover | T cover |
|--------|---------:|--------:|
| Phase 10 default | 11.5% | 78.5% |
| Phase 8-ish | 5.4% | 71.9% |
| Sensitive (thr 0.25–0.30) | **20–30%** | 80–83% |

Even aggressive Silero settings recover **&lt;⅓ of audience time**. This is a **SNR / far-field limit**, not a single bad threshold.

---

## 3. Secondary failures (on the small recovered residue)

### 3.1 Auto-K prefers 2 over 3

Phase 10 `scores_by_k`: silhouette **K=2 = 0.365**, **K=3 = 0.342** (close).  
Complexity penalty then selects **K=2**. With almost no student windows, K=3 has little support anyway.

### 3.2 Tiny residual → `unassigned`

Recovered non-teacher cluster ≈ **10 s** → role `unassigned` (`unassigned_max_share=0.04`), so **student_talk_s = 0** even when a second cluster exists.

Eval still maps that residual to S1 — metrics show “2 speakers” but **0 student talk**.

### 3.3 ASR also misses most quiet audience

Only **25 / 1019** words fall outside VAD (3 regions). ASR does not magically hear the quiet audience either. Complementary word→VAD fill helps **some** gaps but cannot recreate inaudible turns.

---

## 4. Ruling out other hypotheses

| Hypothesis | Verdict |
|------------|---------|
| MCS absorbs genuine students | **Not primary** — student mass never embedded |
| Opening bumper absorb | **Not B’s issue** (interactive mid-clip) |
| Word-assign drops students | Secondary; most GT student time is silence upstream |
| Teacher ID absorbs residual | Residual marked unassigned, not teacher — still zero student talk |
| Short window filter alone | Contributes, but VAD miss dominates |

---

## 5. Implications for safe fixes (protect A/C)

Must **not** globally loosen clustering so A returns to K=2 bumper-student.

Compatible directions:

1. **Gap speech recovery** — conservative energy / ASR-word fill in silence gaps (helps quiet answers; A had 0 words outside VAD).  
2. **Residual outlier re-split** — after dominant speaker found, peel low-cosine islands if mass sufficient (A: high cohesion → no peel).  
3. **Role policy** — small non-opening residual → `student` (or uncertain student), not `unassigned` that zeros student talk.  
4. **K hybrid** — when sil(K+1) ≈ sil(K) **and** residual islands exist, allow extra speaker.

Mentor note: full audience recovery on far-field OCW may remain physically limited without better mics / approved stronger VAD.

---

## 6. Success criteria for Phase 11 diarization

- B: measurable **student_talk_s &gt; 0**, closer to GT (~29 s combined), K closer to 3 when evidence exists.  
- A: keep K=1, no bumper student, DER/talk not regressed.  
- C: keep K=2, talk-time gains preserved.

---

## 7. Resolution (post-implementation)

Implemented general (non-ID-hardcoded) fixes:

1. **Post-ASR speech recovery** (word gaps + quiet energy) — B speech mass +~16 s into VAD.  
2. **Residual role policy** — non-opening small cluster → `student` (not `unassigned`).  
3. **Gated peel** — only when a substantial second speaker is missing; absolute mass gate protects C.

**Outcome:**

| | Phase 10 | Phase 11 |
|--|--------:|--------:|
| B student_talk_s | ~0 | **24.4** (≈ GT S2) |
| B K | 2 | 2 (S1 ~5 s still missing — SNR) |
| A K / DER | 1 / 0.146 | **1 / 0.146** |
| C K / teacher \|err\| | 2 / 44.7 s | **2 / 35.8 s** |

Root cause confirmed: **VAD miss of quiet audience**, not clustering thresholds alone.
