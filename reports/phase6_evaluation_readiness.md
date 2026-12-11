# Phase 6 — Evaluation Readiness Report (InteractIQ / BEA-473)

**Status:** Evaluation workflow prepared for mentor-approved classroom labels  
**Date:** 2026-12-09  
**Constraint compliance:** CPU-only; no cloud inference; no Whisper / ready-made diarization; ASR defaults unchanged  

> This report documents **tooling readiness**. It does **not** claim real classroom performance. Any numeric tables below marked **SYNTHETIC** are fixture-only.

---

## 1. Inspection summary (before changes)

### Evaluation CLI

| Entry | Path |
|-------|------|
| Typer command | `classroom-analytics eval <result.json> --labels-dir labels -o results --collar 0.25` |
| Script wrapper | `scripts/evaluate.py` |
| Core metrics | `src/classroom_analytics/pipeline/eval_metrics.py` |
| Speaker↔GT map | `src/classroom_analytics/pipeline/teacher_eval.py` (`map_pred_to_gt`, Hungarian max-overlap) |
| Label I/O | `src/classroom_analytics/labels_io.py` |

### Ground-truth format (existing)

| File | Schema |
|------|--------|
| `<id>.meta.json` | `recording_id`, `labelled_range.{start_s,end_s}`, optional `annotator` / `notes` |
| `<id>.turns.jsonl` | `{start_s, end_s, label}` with `T` / `S#` / `silence` |
| `<id>.questions.jsonl` | `{start_s, end_s, label, text?}` with asker `T` or `S#` |

Templates: `labels/example_class.*` (format demo / smoke test only).

### Metrics already implemented

- Frame-based **DER-like** score with collar (default 0.25 s)
- Speaker-count error (`pred_K − gt_K`)
- Teacher talk-time absolute / relative error
- Question P/R/F1 for teacher and student (IoU≥0.5 **or** midpoint-in-interval)
- RTF passthrough from `result.meta.realtime_factor`

---

## 2. Current evaluation limitations (honest)

1. **DER is simplified / DER-like, not NIST `md-eval` / pyannote reference DER.**  
   - Frame hop 10 ms; FA + MISS + SPEAKER_ERROR over non-collar frames.  
   - Denominator = **GT speech frames** (not “scored region” in the NIST sense).  
   - Collar ignores frames near GT boundaries; implementation is project-local.  
   - Unmapped predicted speakers (extra `SPK_*` with no Hungarian GT assignment) score as speech via an internal sentinel → **FA** on silence / **speaker error** on GT speech.  
   - Do **not** compare published numbers to papers that cite NIST DER without noting this.

2. **Label validation was previously minimal** (JSON parse + float cast only). Overlaps, bad labels, and out-of-range times were not rejected.  
   → **Addressed** in this phase via `LabelValidationError` in `labels_io`.

3. **Question matching is generous** (midpoint OR IoU). This can inflate F1 vs strict onset matching.

4. **Teacher talk-time** prefers `metrics.teacher_talk_s` when the labelled range ≈ full file duration; otherwise sums timeline segments with `role==teacher`. Annotators must keep `recording_id` / duration consistent.

5. **`example_class` questions include a student Q at ~90 s** while the published turn sample only illustrates the first ~25 s of speech. Meta range is 0–600 s (valid), but annotators should still keep turns dense across the labelled window for real eval.

6. **No real mentor-approved classroom scores are produced here.** Hand-in still requires ≥3 labelled recordings + local WAVs (audio never committed).

7. **Pipeline / ASR defaults were not modified** (`full_file` Nano remains default).

---

## 3. Work completed this phase

| Deliverable | Location |
|-------------|----------|
| Annotation guide | `docs/ANNOTATION_GUIDE.md` |
| Label schema validation | `src/classroom_analytics/labels_io.py` |
| Edge-case tests | `tests/test_eval_edge_cases.py`, `tests/test_labels_validation.py` |
| Synthetic eval artefact | `reports/phase6_synthetic_eval.json` (**SYNTHETIC**) |
| This readiness note | `reports/phase6_evaluation_readiness.md` |
| Hand-in evidence list | `HANDIN.md` (Phase 6 evidence section) |

### Edge cases covered by tests

| Case | Expected behaviour |
|------|--------------------|
| Perfect speaker match | Near-zero DER; F1=1 for matching questions |
| Speaker ID permutation | Hungarian map recovers `T`/`S#`; low DER |
| Missing predicted speaker | `speaker_count_error < 0`; miss component ↑ |
| Extra predicted speaker | `speaker_count_error > 0`; false-alarm ↑ |
| Partial / collapsed speakers | DER ↑ via miss and/or speaker_error |
| Incorrect teacher identity | Teacher talk-time \|err\| ↑ vs GT `T` |
| Incorrect question labels | Teacher/student P/R/F1 degrade |

### Teacher talk-time verification

`gt_teacher_talk_s` sums GT intervals labelled `T` clipped to the labelled range. Tests assert exact values on synthetic timelines (e.g. 4 s + 3 s = 7 s).

### Question P/R/F1 verification

Unit test constructs TP=1, FP=1, FN=1 → P=R=F1=0.5 exactly.

---

## 4. How to run evaluation (mentor-approved audio only)

```bash
# After analyze on a local WAV (audio stays outside git):
classroom-analytics analyze data/raw/class_001.wav -o outputs

# Validate labels load:
python -c "from pathlib import Path; from classroom_analytics.labels_io import load_recording_labels; load_recording_labels(Path('labels'), 'class_001')"

# Score:
classroom-analytics eval outputs/class_001/result.json --labels-dir labels -o results
```

Ablation A1 (required for hand-in):

```bash
classroom-analytics analyze data/raw/class_001.wav -o outputs/class_001_auto --speaker-count auto
classroom-analytics analyze data/raw/class_001.wav -o outputs/class_001_fixed2 --speaker-count fixed2
classroom-analytics eval outputs/class_001_auto/class_001/result.json --labels-dir labels -o results
classroom-analytics eval outputs/class_001_fixed2/class_001/result.json --labels-dir labels -o results
```

---

## 5. Synthetic sample report

See `reports/phase6_synthetic_eval.json`.

**Banner:** every synthetic artefact includes `"synthetic": true` and notes that values are **not** classroom results.

---

## 6. Exit criteria for Phase 6 readiness

- [x] Eval CLI + script documented  
- [x] Annotation guide with speaker / time / role / question examples  
- [x] Malformed / overlapping speech labels rejected  
- [x] Synthetic edge-case tests for DER, talk-time, question F1  
- [x] DER characterised as simplified frame-based DER-like  
- [ ] Real ≥10 min labels × ≥3 mentor-approved recordings (local; not fabricated here)  
- [ ] Real `results/*_eval.json` from those recordings  

**ASR / diarization defaults:** unchanged.

---

## 7. Test suite (exact)

```text
101 passed in 9.30s
```

Command: `python -m pytest -q` (project venv, CPU-only). Includes `tests/test_eval_edge_cases.py` and `tests/test_labels_validation.py`.
