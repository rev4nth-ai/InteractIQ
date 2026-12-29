# InteractIQ ground-truth evaluation

Date: 2026-12-23

Predicted speaker IDs are not ground truth. This document describes the human annotation workflow and the scoring rules. It does not report a real-classroom accuracy percentage, because the latest consented recording still has no verified speaker timeline.

## What changed

Ground-truth annotations are stored separately from automated predictions.

- Local file: `analysis/<session_id>/ground_truth.json`
- Database table: `ground_truth_annotations`
- Original automated file: `analysis/<session_id>/result.json` is not rewritten when annotations are saved

The report page can load an annotation draft copied from the predicted timeline. A reviewer can change speaker labels, including `T`, `S1`, `S2`, additional `S#` IDs, `OVERLAP`, and `UNKNOWN`. Saving a draft does not produce accuracy scores. Scores appear only after `review_status` is `verified`.

## Annotation format

The JSON document contains:

| Field | Purpose |
| --- | --- |
| `recording_id` | Session or recording identifier |
| `duration_s` | Recording duration |
| `annotation_version` | Schema version, currently `1.0` |
| `annotator` | Human reviewer |
| `review_status` | `draft`, `in_review`, or `verified` |
| `speakers` | Teacher, students, and anonymous IDs |
| `turns` | Start, end, speaker label, overlap/unknown flags, transcript text, question flag, review status |
| `words` | Optional manually verified transcript words |
| `questions` | Optional question annotations |
| `lesson_segments` | Optional lesson-relevance annotations |

Speaker labels must match `T`, `S#`, `OVERLAP`, `UNKNOWN`, or `silence`. Turns must have a positive duration and must not end after the recording.

## Review workflow

1. Open a completed report.
2. Load the annotation draft. The draft is a copy of the prediction, not verified ground truth.
3. Correct speaker labels against the recording.
4. Mark overlap only where speech is actually simultaneous.
5. Save the annotation. The original `result.json` remains the audit copy.
6. Mark the annotation verified only after the human review is complete.

API:

- `GET /api/sessions/{id}/ground-truth`
- `POST /api/sessions/{id}/ground-truth`

If no annotation file exists, the GET endpoint returns a draft and does not write it as verified ground truth.

## Scoring methodology

Implemented in `src/classroom_analytics/pipeline/accuracy_eval.py`.

Scores are withheld unless `review_status` is `verified`.

### Diarization

- DER uses the existing frame scorer with a 0.25 s collar.
- Miss, false alarm, and speaker confusion are reported separately.
- Anonymous predicted IDs are aligned to ground-truth IDs by maximum temporal overlap.
- Speaker attribution accuracy is the fraction of predicted segments whose midpoint maps to the ground-truth speaker.
- Speaker-count accuracy compares the predicted speaker set with the ground-truth speaker set.
- Ground-truth `OVERLAP` and `UNKNOWN` turns are excluded from single-speaker DER.

### Transcription

WER is computed only when manually verified words exist. The scorer reports substitutions, deletions, insertions, and WER against the reference token count.

### Questions

Teacher and student questions are scored separately for precision, recall, and F1. Attribution accuracy uses the role-specific precision of matched questions.

### Talk time

The scorer reports absolute error for teacher talk, student talk, silence, and each mapped speaker, plus duration reconciliation of predicted talk, silence, and uncertain time against recording duration.

### Lesson intelligence

When human lesson segments exist, on-topic, related, off-topic, and unclear labels are scored with precision and recall. Concept-coverage agreement is the overlap between human-listed concepts and predicted matched concepts. Lesson relevance is not treated as proof of learning.

## Current evaluation status

| Recording | Verified ground truth | Accuracy reported |
| --- | --- | --- |
| `b4181df6e5d6471098730ee87be80369` | No | No |

The public report for that session currently shows: `No verified ground truth is stored for this session. Accuracy percentages are withheld.`

A draft annotation was loaded in the live report UI during deployment verification. It was not saved, and the original `result.json` checksum stayed `d81ae5dea85527b7ded259c948c3d6864baca093d12dcd300f972a4e114f418e`.

## Files

- `src/classroom_analytics/ground_truth.py`
- `src/classroom_analytics/pipeline/accuracy_eval.py`
- `src/classroom_analytics/api/app.py`
- `src/classroom_analytics/api/db.py`
- `db/migrations/004_ground_truth.sql`
- `frontend/src/pages/ReportPage.tsx`
- `tests/test_ground_truth_eval.py`
