# InteractIQ next-phase roadmap

Date: 2026-12-23

The application now has a ground-truth workflow, an accuracy scorer that withholds unverified scores, an updated overlap rule, a deployed EC2 build, and a new CPU benchmark. The next phase is human verification and broader real recordings.

## Immediate

1. Annotate session `b4181df6e5d6471098730ee87be80369` in the report review UI.
2. Mark the annotation verified only after speaker turns, overlap, and questions have been checked against the recording.
3. Run the ground-truth evaluator and record DER, attribution accuracy, talk-time error, and question F1.
4. Keep the original `result.json` unchanged.

## Real recordings still missing

Collect consented recordings, with permission, for:

- one teacher and one student
- one teacher and three, five, and ten students
- similar-sounding voices
- verified overlapping speech
- background noise
- different microphone distances

Do not fill those gaps with synthetic audio and then report classroom accuracy.

## Diarization

- Keep automatic speaker-count selection.
- Keep the 1.5 s / 0.75 s defaults unless a verified recording shows a better setting.
- Review the nine remaining 0.04 s overlap ties by ear.
- Preserve short genuine speakers.
- Do not invent student identities from mixed meeting audio.

## Questions and lesson analytics

- After transcript review, score question precision and recall on verified questions.
- Keep unknown attribution when speaker confidence is insufficient.
- Review lesson labels against the teacher-supplied objectives.
- Continue to state that lesson relevance is not proof of learning.

## Product and operations

- Decide whether question type and confidence should become database columns.
- Treat missing-object PDF cleanup HTTP 400 as a non-blocking storage warning, or skip delete when the PDF was never stored.
- Keep video disabled until a consented sample is checked.
- Replace the Quick Tunnel with a named hostname only after the owner provides a domain.
- Do not rotate credentials as part of routine validation.

## Success criteria for the next milestone

- At least one real recording has verified ground truth.
- Accuracy numbers are reported only for that verified recording.
- Scenario gaps remain explicit.
- The public health check and a consented end-to-end session still pass on the existing EC2 host.
