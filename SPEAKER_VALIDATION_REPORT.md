# Speaker validation report

Date: 2026-12-22

Speaker IDs remain anonymous session predictions. They are not verified identities. No human-labelled ground truth was available for the recordings used in this pass, so precision, recall, and diarization error rate are not reported.

## System behaviour preserved

- Custom agglomerative clustering remains the diarization method
- Speaker count is not forced to ten
- Teacher-first role assignment remains provisional
- Uncertainty flags remain visible
- Manual corrections preserve original predictions
- pyannote, NeMo, and WhisperX were not introduced

## Observed production outputs

### Short smoke, 13.68 s

- Predicted speakers: 2
- Roles: `T` predicted teacher, `S1` predicted student
- Teacher-rule confidence: 0.65
- Review status: uncertain
- Reasons shown: mixed recording, unverified roles, fewer than three speakers, no teacher microphone reference
- Overlap markers: 1
- Talk time: teacher 6.2 s, student 4.9 s

### Longer classroom, 269.16 s

- Predicted speakers: 3
- Teacher talk: 150.699 s
- Student talk: 90.059 s
- Questions: 6
- Lesson relevance: 55.72% as a lexical indicator, not a learning score

## What can be said

The pipeline produced anonymous speaker IDs, teacher/student role estimates, talk-time totals, question attribution, and uncertainty notes on real classroom audio. The UI and PDF both preserve those uncertainty indicators.

## What cannot be said

- No speaker-attribution precision or recall
- No DER
- No teacher/student classification accuracy
- No question-attribution accuracy
- No claim that `T` or `S1` is a named person

A later human review of the longer recording, with timestamped speaker turns, is required before any accuracy number is published.
