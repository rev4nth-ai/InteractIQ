# InteractIQ test results

Date: 2026-12-23

Synthetic tests check code contracts. They do not establish real-classroom accuracy. No DER, WER, or question precision/recall is reported for the latest recording because that recording has no manually verified speaker labels or reference transcript.

## Backend

Command:

```text
.venv\Scripts\python.exe -m pytest -q --tb=line
```

Result: **236 passed** in 12.24 s.

New coverage in `tests/test_classroom_scenarios.py`:

1. One teacher and one student, automatic K
2. One teacher and two students, automatic K
3. One teacher and ten students, automatic K is not forced to 3
4. Short student acknowledgement stays on its speaker
5. Long student answer stays one speaker
6. Teacher question followed by a student answer
7. Rapid speaker changes split the timeline
8. Similar synthetic voices are not forced apart
9. Silence has no voiced duration
10. Overlapping windows keep an unknown state
11. A brief distinct speaker is not absorbed only for short duration
12. Teacher microphone and meeting audio together
13. Unknown questions are not assigned to the teacher
14. Overlap is not counted as student talk
15. Speaker corrections do not rewrite original `result.json`

Existing regression coverage in `tests/test_latest_report_regression.py` remains:

- centroid refinement of windows left on the wrong existing cluster
- preservation of a short distinct speaker
- microphone-quiet speech not kept on the microphone speaker
- boundary ties not forced onto the teacher
- short spoken acknowledgements not smoothed away
- student question attribution and question type
- modal student statements not counted as questions
- lesson coverage using supplied concepts
- participation and duration reconciliation
- PDF participation and short-speaker warning

## Frontend

```text
npm test
```

Result: **6 files, 20 tests passed**.

```text
npm run build
```

Result: `tsc --noEmit` and Vite build succeeded. The production JS chunk is 790.65 kB (gzip 229.38 kB). Vite warned that the chunk is larger than 500 kB. The build completed.

## Latest recording replay

A full local Nano rerun was not repeated in this pass. The original EC2 run remains the full-pipeline benchmark.

The stored VAD and Nano transcript were replayed through the updated P2–P4 path with the teacher microphone.

Observed replay results, not ground truth:

- Method: `agglomerative_silhouette+centroid_refine+mcs+mic_activity`
- Predicted K: 3
- Speaker-count uncertain: true
- Silhouette: 0.328
- The seven cited answers were assigned to `S2` / student
- Known S1 words at 43.9 s stayed `S1`
- Known teacher words at 53.0 s stayed `T`
- Teacher talk 173.6 s, student talk 158.36 s, silence 34.66 s, uncertain/overlap 6.83 s
- Duration accounted for: 373.45 s of 373.26 s, delta 0.19 s, within 0.75 s
- Questions: 13 (11 teacher, 2 student)
- Lesson relevance 85.31%, concept coverage 71.43%, off-topic 6.67 s

Not measured on this recording:

- Diarization error rate
- Word error rate
- Question precision and recall
- Talk-time absolute error against human labels

Those require manually verified annotations.
