# InteractIQ accuracy improvements

The audio pipeline was kept: Silero VAD, Cohere Transcribe 2 Nano, SpeechBrain ECAPA-TDNN, and custom agglomerative clustering. Speaker count is still automatic. No Whisper, pyannote, NeMo, or ready-made diarizer was added. Production inference remains CPU-only and offline.

## Diarization

`src/classroom_analytics/pipeline/clustering.py`

- After automatic clustering, windows are reassigned to the nearest full-set centroid only when the cosine margin is at least 0.04.
- This repairs assignments made from subsample centroids. It does not choose K.
- On the latest recording, the method became `agglomerative_silhouette+centroid_refine+mcs+mic_activity`.
- Short clusters are no longer absorbed only because they are shorter than 4 seconds. A short cluster is absorbed when it resembles a larger speaker, or when it is short **and** internally inconsistent. A brief but coherent cluster is kept.

`src/classroom_analytics/pipeline/mic_activity.py`

- If a teacher microphone track aligns with the class recording, windows labeled as the microphone speaker are moved off that cluster when the microphone is quiet and another existing cluster is a plausible match.
- The check does not create a new speaker and does not force microphone-active windows onto the teacher.
- Negative labels from the voiced-duration gate are ignored when scoring microphone clusters.
- On the replay, alignment was usable (correlation 0.393, lag -0.03 s). The microphone cluster was the teacher cluster. No extra windows needed moving after centroid refinement.

`src/classroom_analytics/pipeline/p2.py`

- Accepts an optional teacher microphone.
- Windows with less than 0.30 s of voiced audio are excluded from embedding and clustering, then left unlabeled.
- On this recording every kept window passed that gate: 438 clustered windows, 0 low-voiced windows.
- Records embedding-window quality, cluster within-cluster cosine, centroid similarity, and whether the automatic speaker count is uncertain.
- The latest replay marked the speaker count uncertain. K stayed 3. K was not forced.

`src/classroom_analytics/pipeline/timeline.py`

- Overlapping hop windows that vote for different speakers at nearly equal strength become `OVERLAP` instead of a confident speaker.
- `OVERLAP` is an explicit unknown state. It is not remapped to a student ID.

`src/classroom_analytics/pipeline/resegmentation.py`

- A short sandwiched island is no longer absorbed when ASR words fall inside it. Short spoken acknowledgements stay available for review.
- An `OVERLAP` island is not absorbed into the speaker on either side.

## Word-to-speaker alignment

`src/classroom_analytics/pipeline/word_assign.py`

- Each word is assigned by temporal overlap with diarization segments.
- Teacher preference on ties was removed.
- Weak boundary majorities and ties are marked `uncertain_overlap`. Near-ties can remain `UNKNOWN`.
- Words that fall on an `OVERLAP` segment become `UNKNOWN` with role `unknown`.
- A missing or non-positive word span uses a phrase-timestamp fallback and is marked as such. Precise word times are not invented. The fallback no longer defaults a missing role to student.
- The latest Nano transcript already has word timestamps, so the fallback was not the path used for this recording.

## Questions

`src/classroom_analytics/pipeline/questions.py`

- Each question now has `question_type` and `confidence`.
- Types distinguish teacher questions, student questions, rhetorical questions, unclear questions, and ASR-like artifacts.
- Duplicate questions with the same text within 1.5 s are skipped.
- Question speaker comes from the assigned words, not from a surrounding teacher turn.
- A question on an unknown or overlapping speaker stays `unknown` / `unclear`. It is not rewritten as a teacher or student question.
- A student sentence that starts with a modal such as `might` and has no question mark is no longer counted as a question.

## Lesson intelligence

`src/classroom_analytics/pipeline/lesson_analytics.py`

- Concept coverage counts only the teacher-supplied `key_concepts`.
- Matching still uses subject, title, topic, objectives, and syllabus text.
- Each classified turn includes a reason, matched concept, and confidence.
- Off-topic, related, on-topic, and unclear remain separate.
- A student answer that follows a lesson-aligned teacher prompt can be marked related when the answer itself does not repeat the concept phrase.
- Shared syllabus wording can also mark a turn related.
- The output states that alignment is not proof of learning.
- No cloud model was added. No local text-embedding model was already part of the CPU pipeline, so the comparison remains lexical plus syllabus and turn-context evidence.

## Participation, reports, persistence, and video

- `participation.py` records speaker talk, turns, average turn length, short and long turns, student replies after teacher questions, unanswered teacher questions, silence intervals, possible interruptions, uncertain duration, uncertain words, and duration reconciliation with a 0.75 s tolerance.
- Uncertain and overlap turns are excluded from teacher and student talk.
- Low talk time is not treated as inattention.
- PDF, Markdown report, and the React report page show participation, question type/confidence, unclear questions, short-speaker warnings, speaker-count uncertainty, empty-turn review flags, and uncertain words.
- Speaker corrections still write a reviewed copy. The original `result.json` is left unchanged.
- The worker persists the automated prediction plus attached lesson, video, and speaker intelligence. It does not persist the reviewed role rewrite as the original prediction.
- Session deletion now attempts private storage cleanup for the session audio, report JSON, PDF, and video object when those keys exist.
- Video analysis remains optional and off by default. Skipped analysis reports confidence 0.0 and `speaking_proven: false`. Face detection is not identity, and looking toward a camera is not treated as attention.

## What changed on the latest recording replay

These are replay measurements, not verified accuracy:

| Metric | Original report | Previous replay | Latest replay |
| --- | --- | --- | --- |
| Predicted speakers | 3 | 3 | 3 |
| Teacher talk | 221.8 s | 175.8 s | 173.6 s |
| Student talk | 117.0 s | 162.8 s | 158.36 s |
| Uncertain / overlap | not reported | not reported | 6.83 s |
| S2 talk | 1.6 s | 47.5 s | 47.47 s |
| Questions | 15 | 13 | 13 (11 teacher, 2 student) |
| Cited answers labeled teacher | 7 of 7 | 0 of 7 | 0 of 7 |
| Lesson relevance | 86.2% | 86.99% | 85.31% |
| Concept coverage | 67.5% | 71.43% | 71.43% |
| Off-topic duration | 27 s | 8.91 s | 6.67 s |

The seven cited answers stayed on predicted student `S2`. The talk-time change from the previous replay is mostly the new overlap state at speaker changes. Lesson relevance moved because some turn boundaries changed. None of these figures are a verified accuracy score.

The latest replay also reported:

- speaker-count uncertain: true
- teacher confidence: 0.7149
- uncertain or overlapping words: 20
- empty review turns: 0.00–0.64 s teacher, plus two overlap spans with no words
