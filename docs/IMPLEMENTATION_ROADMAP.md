# InteractIQ roadmap

Updated 30 December 2026. Written for the project owner and engineers. It builds on [INTERACTIQ_CURRENT_STATE_AUDIT.md](INTERACTIQ_CURRENT_STATE_AUDIT.md) and replaces the root `IMPLEMENTATION_ROADMAP.md` and `INTERACTIQ_NEXT_PHASE_ROADMAP.md`.

## Done on 28 and 29 December

- **Trust.** Corrections change every figure, accuracy is measured on the automated result only, and 22 security findings are fixed.
- **Accuracy.** Student voices are told apart, the teacher is chosen by three clues or by the teacher's own microphone, and waiting time is measured between words. Checked on twelve public classes.
- **Speed.** Ten minutes of class take about two minutes instead of more than four.
- **People.** Accounts wait for approval, invitations must be accepted, and administrators see problems, use, and activity.
- **Learning.** Class lists, marksheets with checks, quizzes with a key, a history of changed marks, and progress over time.
- **Evaluation.** A page to check a class by ear, and tools to score reports.
- **Video.** People in view and possible hand raises. Off by default.
- **AI.** Every answer is checked against its sources. Rules replace the model where it was not good enough.

## Done and released on 30 December

Better voices in long classes, one account of time, measured confidence, purposes and outcomes of questions, a lesson plan that can be added after the class, corrections of text and questions, and a clearer report and PDF. See [DIGITAL_ID_IMPROVEMENT_REPORT.md](DIGITAL_ID_IMPROVEMENT_REPORT.md).

## Next, in order

| Step | Work | Needs from you | Effort |
|---|---|---|---|
| 1 | Name an administrator and remove the test account | Your confirmed login address | 10 minutes |
| 2 | Decide whether the repository should be private. It is public now | A decision | 10 minutes |
| 3 | A permanent web address | A domain | 1 hour |
| 4 | Record three real classes, one with a microphone on the teacher | Consent and a friendly school | A few days |
| 5 | Check five minutes of each class by ear | A listener, 30 minutes for each class | 2 hours |
| 6 | Decide how long recordings are kept, then schedule the clean-up | A decision | 1 hour |
| 7 | Daily backup of recordings and database, and one tested restore | Where to store it | 1 day |
| 8 | Show the AI notes and quizzes to three teachers | Their time | 1 week |
| 9 | Bring the server and the database into one region. They are in Sydney and Tokyo, so every page waits for several trips of 105 ms | A decision where your schools are | 1 day |

**Why 1 to 3 come first.** Until step 1, nobody can approve new accounts except an automated test account. Step 2 matters because the documents describe the server and open security points. Until step 3, a restart of the tunnel breaks sign-up emails.

**Why 4 and 5 matter most.** Every accuracy figure so far comes from public recordings. Real classrooms are noisier, students are younger and further away, and accents differ.

## Then, depending on what the real classes show

| If this turns out weak | Do this |
|---|---|
| Short student replies are missed | A second microphone near the students first. Then use the teacher's microphone to assign each turn, not only to find the teacher. That can only be tested with real pairs of recordings |
| Two teachers share a class, or a student leads it | Allow several teachers, or none |
| Questions are missed or wrong | Tune the rules on your own checked classes |
| Two classes end at the same time | Move the analysis to a second machine |
| AI notes are not useful | Try Qwen3.5 4B on a server with 16 GB |

## Later

| Area | Work | Why it waits |
|---|---|---|
| Lessons | Fill lesson terms from a chosen document. Check the comparison by meaning with segments that a teacher has labelled | Needs real lesson plans |
| Students and parents | Their own view of marks and plans | Needs consent rules and identity decisions |
| Languages | Reports and speech in other languages | Only English was tested |
| Sessions in PostgreSQL | Reports survive a lost server | Needs a migration plan for existing files |
| Scanned documents | Text recognition | Only if schools need it |
| Emails | Invitations and finished reports | Needs a mail service |
| Updates | `torch` 2.13 or later, with a new speed and accuracy check | Closes a known weakness |

## Rules that stay

- No Whisper, WhisperX, pyannote, NeMo, ready-made diarizer, cloud speech, or GPU.
- No link between a voice and a named student without a consent-based process.
- No attention, emotion, or ability claims from video or speaking time.
- An algorithm changes only when it improves measured results without harming the others.
- A class that was used to choose a setting is no longer a fair test of it.
