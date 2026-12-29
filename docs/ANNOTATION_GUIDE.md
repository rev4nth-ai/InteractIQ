# InteractIQ / BEA-473 — Ground-Truth Annotation Guide

This page describes label **files** for the command line. To check a class by ear in the website, see [HUMAN_ANNOTATION_GUIDE.md](HUMAN_ANNOTATION_GUIDE.md).

**Audience:** mentors and authorised annotators preparing classroom evaluation labels  
**Privacy:** labels only — **never** commit classroom audio, student names, or identifiable faces/voices  
**Scope:** English-medium recordings approved for evaluation use

This guide matches the label schema consumed by:

```bash
classroom-analytics eval <result.json> --labels-dir labels -o results
# or
python scripts/evaluate.py <result.json> --labels-dir labels --out-dir results
```

---

## 1. Files per recording

For each recording id (e.g. `class_001`), create **three** files under `labels/`:

| File | Required | Purpose |
|------|----------|---------|
| `<id>.meta.json` | Yes | Labelled time window + annotator metadata |
| `<id>.turns.jsonl` | Yes | Speaker timeline (teacher / students / silence) |
| `<id>.questions.jsonl` | Recommended | Question events with asker role |

Templates: `labels/example_class.*` (synthetic / format demo only).

---

## 2. Meta file (`<id>.meta.json`)

```json
{
  "recording_id": "class_001",
  "labelled_range": {
    "start_s": 0.0,
    "end_s": 600.0
  },
  "annotator": "VG",
  "notes": "First 10 minutes of mentor-approved recording. No student names."
}
```

### Rules

| Field | Rule |
|-------|------|
| `recording_id` | Must match the basename used in filenames and `result.json` → `meta.recording_id` |
| `labelled_range.start_s` | ≥ 0 |
| `labelled_range.end_s` | **>** `start_s` |
| Duration | **≥ 10 minutes** (600 s) of labelled range for hand-in |
| `annotator` | Initials only |
| `notes` | Optional; no PII |

All turn and question timestamps **must lie inside** `[start_s, end_s]`.

---

## 3. Speaker IDs and roles (`turns.jsonl`)

Each line is one contiguous segment:

```json
{"start_s": 0.00, "end_s": 8.50, "label": "T"}
{"start_s": 8.50, "end_s": 10.20, "label": "S1"}
{"start_s": 10.20, "end_s": 14.00, "label": "silence"}
{"start_s": 14.00, "end_s": 22.30, "label": "T"}
{"start_s": 22.30, "end_s": 25.10, "label": "S2"}
```

### Allowed `label` values

| Label | Meaning |
|-------|---------|
| `T` | Teacher |
| `S1`, `S2`, `S3`, … | Distinct anonymous students (stable IDs within one recording) |
| `silence` | Non-speech / no scored speaker |

**Do not** use names, seat numbers, or real IDs.

### Teacher vs student roles

- Exactly one teacher identity: always `T`.
- Students are `S#` only. Reuse the same `S#` for the same person throughout the labelled range.
- Role for metrics:
  - Teacher talk-time = total duration of turns labelled `T` inside the labelled range.
  - Student talk-time is not required as a separate GT file; DER uses all speech labels.

### Timestamps

| Rule | Detail |
|------|--------|
| Units | Seconds from audio start (`float`) |
| Ordering | Prefer chronological by `start_s` |
| Interval | `end_s` **>** `start_s` |
| Coverage | Prefer contiguous coverage of the labelled range (speech + silence) |
| Overlap | **Speech-vs-speech overlap is invalid** (loader rejects overlaps &gt; 50 ms). Silence may abut speech. |
| Precision | Aim for ~0.1–0.25 s; evaluation uses a **0.25 s collar** around GT boundaries |

### Example — short exchange

```text
0.00–12.40  T        Teacher explains derivatives
12.40–13.10 silence  Brief pause
13.10–15.80 S1       Student answers
15.80–21.00 T        Teacher follow-up
```

JSONL:

```json
{"start_s": 0.0, "end_s": 12.4, "label": "T"}
{"start_s": 12.4, "end_s": 13.1, "label": "silence"}
{"start_s": 13.1, "end_s": 15.8, "label": "S1"}
{"start_s": 15.8, "end_s": 21.0, "label": "T"}
```

---

## 4. Question events (`questions.jsonl`)

Each line is one question event:

```json
{"start_s": 12.01, "end_s": 14.20, "label": "T", "text": "What is the derivative of x squared?"}
{"start_s": 90.00, "end_s": 91.10, "label": "S2", "text": "Is it 2x?"}
```

### Fields

| Field | Required | Meaning |
|-------|----------|---------|
| `start_s` / `end_s` | Yes | Span of the **question utterance** (not the answer) |
| `label` | Yes | Asker: `T` (teacher question) or `S#` (student question) |
| `text` | Optional | Verbatim or close paraphrase; no student names |

### Teacher questions vs student questions

| Asker | `label` | Counted in eval as |
|-------|---------|--------------------|
| Teacher | `T` | `questions_teacher` P/R/F1 |
| Student | `S1` / `S2` / … | `questions_student` P/R/F1 |

### What counts as a question

Include:

- Explicit interrogatives (“What is…?”, “Can anyone…?”)
- Clear rising-tone requests for an answer in classroom context
- Student clarification questions (“Is it 2x?”)

Exclude (unless mentor protocol says otherwise):

- Rhetorical flourishes with no expected answer
- Pure commands (“Open your books.”)
- Answers that happen to contain a question mark in quoted material

### Matching against predictions

Eval matches a predicted question to GT if **either**:

1. Temporal IoU ≥ **0.5**, or  
2. Predicted midpoint falls inside the GT interval  

Each GT question is matched at most once. Teacher and student pools are scored **separately**.

---

## 5. Alignment with pipeline `result.json`

| GT concept | Pipeline field |
|------------|----------------|
| `recording_id` | `meta.recording_id` |
| Turn speakers `T`/`S#` | Mapped from `timeline[].speaker_id` via Hungarian max-overlap |
| Teacher role | Predicted `speakers[].role == "teacher"` → must map to GT `T` for correct ID |
| Questions | `questions[].asker_role` ∈ {`teacher`,`student`} + timestamps |

Predicted speaker IDs (`SPK_00`, …) **need not** equal `T`/`S#`. Permutation-invariant mapping is applied before DER and talk-time checks that use the map.

---

## 6. Validation (automatic)

`classroom_analytics.labels_io` rejects:

- Missing required fields / invalid JSON
- `end_s <= start_s` or negative times
- Labels outside `T` / `S#` / `silence` (turns) or `T` / `S#` (questions)
- Timestamps outside `labelled_range`
- Speech–speech overlaps &gt; 50 ms
- `meta.recording_id` mismatch with requested id

Fix annotations until loading succeeds:

```python
from pathlib import Path
from classroom_analytics.labels_io import load_recording_labels

load_recording_labels(Path("labels"), "class_001")
```

---

## 7. Quality checklist before submit

- [ ] Mentor approved the recording for evaluation use  
- [ ] ≥ 10 minutes labelled (`end_s - start_s ≥ 600`)  
- [ ] Only anonymous labels (`T`, `S1`, …)  
- [ ] No audio in the repo  
- [ ] `recording_id` matches `result.json`  
- [ ] Questions tagged with correct asker (`T` vs `S#`)  
- [ ] Loader validation passes  
- [ ] Eval run produces `results/<id>_eval.{json,md}`  

---

## 8. Privacy reminders

- Never write student names into `text`, `notes`, or filenames.  
- Prefer `class_001`, `class_002`, …  
- Delete local WAV copies when the assignment ends (`data/raw/` cleared).  
- Labels are the only artefacts that belong in git.
