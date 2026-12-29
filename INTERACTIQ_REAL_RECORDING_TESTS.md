# InteractIQ real-recording tests

Date: 2026-12-23

This inventory uses only recordings that already exist with permission. No synthetic fixture is treated as real-classroom performance. No recording was fabricated for a missing scenario.

## Available consented recording

| Field | Value |
| --- | --- |
| Session | `b4181df6e5d6471098730ee87be80369` |
| Source | Google Meet classroom recording |
| Duration | 373.26 s |
| Class WAV | present |
| Teacher microphone WAV | present |
| Verified speaker labels | absent |
| Status | recording available, unverified |

This recording can support later review of a predicted two-student classroom, short acknowledgements, rapid speaker changes, and teacher-microphone plus meeting audio. Predicted labels on that recording remain unverified.

## Scenario inventory

| Scenario | Status | Evidence |
| --- | --- | --- |
| One teacher and one student | Awaiting verified recording | No verified recording stored |
| One teacher and two students | Recording available, unverified | `b4181df6e5d6471098730ee87be80369` |
| One teacher and three students | Awaiting verified recording | No verified recording stored |
| One teacher and five students | Awaiting verified recording | No verified recording stored |
| One teacher and ten students | Awaiting verified recording | No verified recording stored |
| Similar-sounding voices | Awaiting verified recording | No verified recording stored |
| Very short student responses | Recording available, unverified | Short predicted turns exist; identities unverified |
| Rapid speaker changes | Recording available, unverified | Predicted timeline exists; identities unverified |
| Overlapping speech | Awaiting verified recording | Predicted 0.36 s ties are not verified overlap |
| Teacher microphone plus meeting-tab audio | Recording available, unverified | Both WAVs stored for the Meet session |
| Background noise | Awaiting verified recording | No verified recording stored |
| Different microphone distances | Awaiting verified recording | No verified recording stored |

The machine-readable inventory is `evaluation/scenarios/manifest.json`.

## Tests that were run without claiming accuracy

Synthetic and contract tests remain useful for code behavior:

- automatic K is not forced to 3
- a short distinct speaker is preserved
- unknown questions are not assigned to the teacher
- overlap is not counted as student talk
- corrections and ground truth do not rewrite `result.json`

The EC2 full-pipeline rerun used the real 373.26 s WAVs. That rerun measured processing behavior and predicted outputs. It did not create ground truth.

## Deployment smoke recording

A 20 s clip was cut from the consented class WAV for the live smoke test. The clip was uploaded, analyzed, corrected, annotated as draft, and then deleted. That smoke test checked the deployed workflow. It is not an accuracy evaluation.

## Next real-data work

1. Have a reviewer annotate `b4181df6e5d6471098730ee87be80369`.
2. Collect consented recordings for the scenarios still marked awaiting data.
3. Score only verified annotations.
4. Keep unavailable scenarios marked awaiting data.
