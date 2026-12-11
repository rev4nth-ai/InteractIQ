# Phase 9 — Accuracy Validation (Independent Spot-Check)

**Recording:** `yt_rec_a` (MIT OCW 6.006 Lec 1, 0–600 s)  
**Predictions:** `outputs/yt_rec_a/result.json` (Phase 7/8 measured run; not re-fabricated)  
**GT labels:** `labels/yt_rec_a.*.jsonl` (OCW-SRT transcript-timed)  
**Machine check helper:** `reports/phase9_accuracy_spotcheck.json`

Phase 7/8 numeric scoreboards are **immutable baselines**. This document separates **annotation uncertainty** from **model error** on a representative subset.

---

## 1. Subset design

| Window (s) | Focus | Independent judgment |
|------------|-------|----------------------|
| 0–25 | Bumper / intro / speaker ID | Listen via ASR text + GT turns |
| 160–230 | Dense teacher + GT “question” spans | Text + timing |
| 480–600 | Late lecture / GT question tails | Text + roles |
| Full 0–600 | Frame role agreement (0.25 s) | Automated vs GT turns |

GT turns for A are **almost entirely teacher + silence** (no student turns in `yt_rec_a.turns.jsonl`). Any predicted student speech on A is therefore either bumper mis-role or diarization error.

---

## 2. Independent annotations (checked)

### 2.1 Teacher speech

- **GT:** Continuous teacher from ~0.05 s with silence gaps; ~547.6 s teacher talk in eval meta.
- **Independent:** Content is a single instructor lecture (Srini Devadas). No second conversational speaker after the Creative Commons bumper.
- **Pred:** Teacher talk ~412.8 s; **abs error ~134.8 s** (Phase 7/8). Frame agreement teacher+silence+student vs GT: **76.1%**.
- **Model error (not annotation):** Over-silence — pred silence frames 659 vs GT 208 (0.25 s grid). Miss dominates DER (`miss≈0.223` in Phase 8 eval).
- **Annotation uncertainty:** SRT-derived turns glue long sentences; true micro-pauses may be shorter than GT silence islands. That uncertainty **does not** explain a 135 s teacher-talk miss.

### 2.2 Student speech

- **GT:** No `S` turns on A.
- **Independent:** 0–~17 s is **OCW Creative Commons bumper + donation copy**, then “Hi, I’m Srini…”. Bumper is **not** a classroom student; treating it as student is wrong for analytics.
- **Pred:** ~18.6 s assigned to `SPK_00` / student, concentrated in **0–20 s** (`student_fp_windows_vs_gt` in spotcheck JSON).
- **Model error:** False student cluster on bumper/intro timbre or channel difference.
- **Annotation note:** GT labels bumper as `T` (same SRT track). Reasonable for “no student,” but bumper-as-teacher is also imperfect. Either way, **student_talk_pct ≈ 3% is model error relative to classroom intent**.

### 2.3 Questions

GT `questions.jsonl` (5 rows) are **long transcript spans**, often statements that happen to contain “Right?” or syllabus talk — **high annotation uncertainty** for the assignment’s “teacher/student question” metric.

| Pred start | Pred text (trim) | Independent label | Notes |
|------------|------------------|-------------------|-------|
| 0.07 | Creative Commons license… | **Not a question** (FP) | Bumper; role was student in older rescore paths |
| 63.26 | …what’s expected of you. | Weak / rhetorical | Not a clear interrogative |
| 224.98 | …it was a million, **right?** … what’s happening? | **Partial true question** | Matches GT region ~222–279; true interrogative fragment |
| 176.01 | efficient procedures… | Statement (FP vs “question”) | Overlaps GT span that is mostly statement |
| Most other pred Qs | Mid-clause fragments | **FP / segmentation noise** | Sentence splitter marks non-questions |

**Phase 8 Q-T F1** on A remains low (~0.2–0.27 depending on rescoring). Spotcheck matched **3/18** pred spans loosely to GT intervals; several GT “questions” are not interrogatives → **F1 ceiling is annotation-limited**, not only model-limited.

### 2.4 Silence

- GT silence islands exist (e.g. 17.8–22.7, 163–172, …).
- Pred silence **over-covers** speech (miss). Independent: lecture is continuous; pred under-assigns speech to teacher cluster windows.

### 2.5 Speaker changes

- Independent: **one** primary speaker after bumper; speaker changes should be bumper→teacher only.
- Pred: K=2 auto; change at bumper is expected but **role mapping is wrong** (student vs ignore/other).
- Speaker-count GT=1 vs pred=2 → count error = 1 (Phase 7/8).

---

## 3. ASR / word-timestamp quality (subset)

Early transcript (0–25 s) is **intelligible and faithful** to OCW bumper + “Hi, I’m Srini…” (minor spelling: “Davidas” / Devadas). Word timestamps exist and drive clustering windows.

Independent: **ASR content quality is adequate** for this clip; primary classroom-metric damage is **diarization miss + question heuristics + bumper role**, not catastrophic WER.

---

## 4. Separation summary

| Issue | Class |
|-------|--------|
| Teacher talk under-count (~135 s) | **Model** (miss / over-silence) |
| Fake student on bumper | **Model** (clustering/role) |
| Many FP “questions” | **Model** (heuristics) + some **GT over-label** |
| GT long “question” spans that are statements | **Annotation uncertainty** |
| Bumper labelled `T` in GT | Mild **annotation** ambiguity |
| Low student Q F1 on A | **N/A** (no student questions in GT) |

---

## 5. Implications for Phase 9 optimization

- Speeding ASR must **preserve word timestamps** (needed for windows). Alignment-off is diagnostic only.
- Do **not** loosen segment-length filters without re-checking bumper/student FP.
- Accuracy workstreams distinct from RTF: silence miss, bumper handling, question sentence rules.
