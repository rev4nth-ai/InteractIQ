# InteractIQ accuracy benchmark

Date: 2026-12-23

No DER, WER, question F1, talk-time error, or lesson-classification accuracy is reported for the latest classroom recording. Those scores require manually verified annotations. None exist yet.

## What can be measured now

The updated pipeline can be compared with its own earlier predictions, and unit tests can check scoring contracts. Neither measurement is real-world accuracy.

## Latest recording, updated full pipeline on EC2

Session audio: `b4181df6e5d6471098730ee87be80369`  
Duration: 373.26 s  
The original session `result.json` was left unchanged. The updated pipeline was run on copied WAVs under `/home/ubuntu/interactiq/benchmarks/phase2-373`.

Predicted, unverified results:

| Item | Predicted value |
| --- | --- |
| Speaker count | 3, automatic, marked uncertain |
| Method | `agglomerative_silhouette+centroid_refine+mcs+mic_activity` |
| Teacher talk | 176.81 s |
| Student talk | 161.62 s |
| Silence | 34.66 s |
| Uncertain / overlap | 0.36 s |
| Questions | 13 (11 teacher, 2 student) |
| Lesson relevance | 86.95% alignment with supplied lesson terms |
| Concept coverage | 71.43% |
| Off-topic | 5.91 s |
| Duration accounted | 373.45 s of 373.26 s, delta 0.19 s |

These figures are model outputs. They are not verified speaker identities, talk times, or learning scores.

The live stored report for the original session still shows the earlier saved predictions: teacher 221.8 s, student 117.0 s, 15 questions. That file was preserved for audit. The updated-pipeline numbers above come from the isolated EC2 rerun.

## Overlap investigation

The earlier 6.83 s of uncertain timeline came from treating every 1-1 hop vote as overlap. Ordinary speaker transitions were being labeled as simultaneous speech.

The current timeline keeps `OVERLAP` only when:

- three or more windows cover the frame and at least two speakers are present, or
- the two nearest window centers are different speakers and equally close, within 0.04 s

On the EC2 rerun, the remaining uncertain timeline is 0.36 s in nine regions of 0.04 s each:

`3.86–3.90`, `71.29–71.33`, `116.85–116.89`, `159.81–159.85`, `268.49–268.53`, `295.02–295.06`, `312.13–312.17`, `321.02–321.06`, `341.85–341.89`

Those 0.04 s midpoint ties have not been human-verified as simultaneous speech.

## Window and hop experiment

Production defaults remain 1.5 s window and 0.75 s hop. Alternatives were measured on this recording and were not adopted.

| Window / hop | Predicted K | Silhouette | Overlap | P2 wall | Peak RSS |
| --- | --- | --- | --- | --- | --- |
| 1.5 / 0.75 | 3 | 0.328 | 0.36 s | 34.3 s | 1960.9 MB |
| 1.0 / 0.50 | 2 | 0.212 | 0.84 s | 29.8 s | 2069.7 MB |
| 2.0 / 1.00 | 2 | 0.339 | 0.24 s | 28.7 s | 2823.9 MB |

The shorter and longer settings dropped the predicted speaker count from 3 to 2 on this recording. Automatic speaker-count selection was kept. The short predicted speaker was not removed by forcing K.

The window/hop experiment was a local P2 replay after stored VAD. The EC2 full-pipeline run used the production 1.5 / 0.75 defaults.

## Question and lesson contract tests

`tests/test_question_lesson_validation.py` checks:

- direct teacher questions
- rhetorical tags
- student questions
- short questions
- questions without punctuation
- ASR artifacts that are not questions
- duplicate questions
- unknown speaker attribution
- student-answer context after a teacher prompt
- lesson evidence timestamps and the learning disclaimer

These are contract tests, not classroom accuracy.

## Scoring assumptions

- Predicted anonymous IDs are permuted onto ground-truth IDs by overlap, not by name.
- Draft annotations are not scored.
- Missing verified words means WER is omitted.
- Missing lesson annotations means lesson precision/recall is omitted.
- A withheld score is not reported as 0% or 100%.

## What is still required

A human reviewer must annotate the 373.26 s recording, including speaker turns, overlap, questions, and optionally lesson relevance. Only then can DER, attribution accuracy, WER, question F1, and talk-time error be reported.
