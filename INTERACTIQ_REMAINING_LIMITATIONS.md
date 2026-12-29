# InteractIQ remaining limitations

Date: 2026-12-23

## Accuracy

- The latest 373.26 s recording still has no manually verified speaker timeline.
- No DER, WER, question F1, or talk-time error is reported for that recording.
- Predicted `S1` / `S2` labels are anonymous clusters, not confirmed student identities.
- Automatic K stayed 3 on the updated EC2 rerun and is marked uncertain.

## Diarization

- The previous 6.83 s of hop-sized overlap labels was reduced to 0.36 s of 0.04 s midpoint ties. Those ties are still unverified.
- Overlapping 1.5 s windows can still mix voices near a speaker change.
- Similar voices can still collapse or split.
- Window/hop alternatives of 1.0/0.50 and 2.0/1.00 dropped predicted K from 3 to 2 on this recording, so the production defaults were kept.

## ASR, questions, and lesson analytics

- Cohere Nano remains the ASR model. Transcript artifacts are still present.
- Question detection is still mostly textual.
- Lesson scores measure alignment with teacher-supplied terms. They are not proof of learning.
- The updated EC2 rerun predicted lesson relevance 86.95% and concept coverage 71.43%. Those are unverified alignment figures.

## Reports

- The live original session still serves its previously stored predictions. The updated pipeline was benchmarked on copied WAVs so the audit file would not be overwritten.
- Corrections and ground truth are stored separately from `result.json`.
- Draft annotations do not produce accuracy scores.

## Data coverage

- Most requested classroom scenarios still await consented, verified recordings.
- Synthetic tests do not establish real-world performance.

## Deployment and storage

- Video analysis remains disabled.
- EC2 has no Node runtime, so frontend production builds are produced off-host and uploaded.
- Deleting a session attempts to remove a private `report.pdf` object even when no PDF was stored. Storage then returns HTTP 400. Session deletion still completes.
- Application-table RLS is enabled. FastAPI authorization remains required because the backend database role bypasses RLS.
- Private buckets were not opened.

## Next required step

A human must verify the speaker timeline on the consented recording before any real-world accuracy percentage can be claimed.
