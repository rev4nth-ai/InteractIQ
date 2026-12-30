# InteractIQ testing report

Written for engineers and reviewers. Date: 30 December 2026, fourth round of work. Earlier results are in the root `TESTING_REPORT.md`.

## Automated tests

| Suite | 28 December | 29 December | 30 December |
|---|---:|---:|---:|
| Backend, development machine | 252 passed | 574 passed, 1 skipped | 660 passed, 1 skipped |
| Backend, on the server | not run | 575 passed | 661 passed |
| Frontend | 20 passed | 54 passed | 58 passed |
| Type check and production build | passed | passed | passed |

On 30 December one test changed on purpose: it expected the internal name `student_question` in the PDF, which now uses plain words. The test checks those instead.

Tests never read `.env`, so they cannot reach Supabase or a real model.

No check was dropped to make the suite pass. Seven tests described behaviour that was changed on purpose, and were replaced:

| Old test | Why it changed | Now |
|---|---|---|
| Login stays off without Supabase | It switched the login off by accident | Login is required unless it is switched off on purpose |
| Three tests of the automatic voice method | The switch to "teacher first" harmed real classes | One test of the new rule |
| Tie between talk share and questions | Three clues are combined now | The default rule combines the clues |
| Health page reports its settings | It told strangers too much | The settings page reports them |
| Movement in the old video module | The module was rewritten | The same check for the new one |

Three tests of the microphone match kept their names and purpose and were adapted to its new rule.

| New tests cover | File |
|---|---|
| Attacks and mistakes: uploads, documents, login, roles, invitations, limits | `test_security.py` |
| Every number a teacher reads, AI answer checks, search | `test_report_numbers.py` |
| Marksheets, quizzes, mark history, class lists | `test_assessments.py` |
| Checking by ear, listening, repeat analysis, clean-up of old recordings | `test_annotation.py` |
| Video and hand raises | `test_video.py` |
| Splitting mixed voices, skipped speech, scoring against transcripts, kinds of questions | `test_voice_split.py`, `test_skipped_speech.py`, `test_transcript_eval.py`, `test_question_kinds.py` |
| Voice groups by whole turns, short sounds, confidence, doubts | `test_voice_turns.py` |
| Replies, cut and quoted questions, purposes, one account of time, participation | `test_interactions.py` |
| Lesson plan after the class, evidence, comparison by meaning, corrections of text and questions | `test_lesson_plan.py` |
| New pages: marks, quiz, annotation, administration, waiting, invitations | `frontend/src/pages/workflows.test.tsx`, `lib/annotation.test.ts` |

## Tests with real recordings and models

| Test | Result | Details |
|---|---|---|
| Twelve public classes on the server | Teacher right in 12 of 12, 97% of teacher and 94% of student words credited correctly | [YOUTUBE_CLASSROOM_EVALUATION.md](YOUTUBE_CLASSROOM_EVALUATION.md) |
| Eleven public classes with a transcript, old and new method | Digital ID class: linked replies right 13 of 22 before, 13 of 15 now. Others unchanged or slightly better | [DIGITAL_ID_IMPROVEMENT_REPORT.md](DIGITAL_ID_IMPROVEMENT_REPORT.md) |
| Three class videos, whole path | 8 possible hand raises reported, all real raised arms | [VIDEO_INTELLIGENCE_EVALUATION.md](VIDEO_INTELLIGENCE_EVALUATION.md) |
| 431 photos with raised and lowered hands | 88% found, 99% of findings right | same |
| Simulated teacher microphone, 24 cases | 22 right, 2 unsure, none wrong. Released rule: 6 right | [YOUTUBE_CLASSROOM_EVALUATION.md](YOUTUBE_CLASSROOM_EVALUATION.md) |
| Search with 47 questions and 16 unrelated ones | 46 found, 0 of 16 answered by mistake | [RAG_ARCHITECTURE.md](RAG_ARCHITECTURE.md) |
| AI answers on four classes and four articles | Read by hand | [QWEN_OLLAMA_SETUP.md](QWEN_OLLAMA_SETUP.md) |

To repeat the comparison with transcripts, list results and transcripts in a file and run `classroom-analytics benchmark manifest.json --out scores.json`. The format is described at the top of `pipeline/benchmark.py`. MIT's texts are not in this repository; their addresses are in [YOUTUBE_CLASSROOM_EVALUATION.md](YOUTUBE_CLASSROOM_EVALUATION.md).

## Response times on the server

Measured on the server itself, on a copy of the new version with public data. Ten different pages were read, including a full report and a classroom with its trends.

| People at once | Nothing else running: middle, 95% | While a class is transcribed | While voices are compared |
|---|---|---|---|
| 1 | 7 ms, 34 ms | 12 ms, 58 ms | 17 ms, 69 ms |
| 5 | 52 ms, 111 ms | 105 ms, 187 ms | 79 ms, 185 ms |
| 10 | 106 ms, 211 ms | 186 ms, 299 ms | 195 ms, 321 ms |
| 20 | 196 ms, 423 ms | 384 ms, 670 ms | 371 ms, 613 ms |
| 40 | 484 ms, 740 ms | 776 ms, 1304 ms | 698 ms, 1067 ms |

No request failed. The analysis of 10 minutes took 132 s during this traffic, instead of about 123 s. An AI request sent at the same time waited, and was finished 172 s after the recording was started.

The load was kept small on purpose. 40 requests at once is far more than one school produces.

## Live test

Run on 29 December 2026 through the public address with the automated test account: a public MIT clip of two minutes, a simulated teacher microphone, invented names and marks. Everything was deleted afterwards. The six older sessions and two classrooms are untouched. Only 14 entries in the activity log remain, without content.

| Check | Result |
|---|---|
| Seven private routes without login | 401 |
| Upload without consent | Refused |
| Class list, marksheet check, saving, wrong marks, second upload, changed mark with a reason, history | As expected |
| Quiz with a key, answers marked | 5 of 5 |
| PDF document read, false PDF refused, search, search for nonsense | As expected |
| Invitation sent and cancelled | As expected. No email is sent |
| Analysis of 2 minutes | 25 s of computing. The AI request waited |
| Teacher found by the microphone | Yes |
| Video asked for by the class, but off on the server | Not analysed |
| Playing a clip, correcting a voice and undoing it, annotation, PDF, Markdown, CSV | As expected |
| Repeat analysis | Same numbers, first report unchanged, counted once |
| All eight AI features | Completed in 19 to 44 s |
| Administrator page, activity log without names | As expected |
| 13 pages in a real browser | Loaded in 0.8 to 3.7 s. No error, no failed request |
| Deletion | Everything gone |

The live test found three things that the test copy could not show. All are fixed and were checked live again:

- **Live pages were slow.** The database is in Tokyo and the server in Sydney. One trip takes 105 ms, and every read made four. Now it makes one.
- **The microphone match failed on a short discussion,** because the two recordings were lined up by loudness. The rhythm of speech is used now.
- **A quiz contained the option "answer_id".** Such questions are dropped.

| Live page, seen from India | Before | Now |
|---|---:|---:|
| Own profile | 1.2 s | 0.4 s |
| List of sessions | 1.2 s | 0.4 s |
| One classroom | 1.3 s | 0.3 s |
| Trends of a classroom | 2.3 s | 0.8 s |
| Students of a classroom | 2.3 s | 0.9 s |

About 0.2 s of each is the way between the computer used for the test and the server. A database in the same region as the server would save most of the rest.

## Not tested

- Accuracy against labels made by a person who listened, because none exist.
- A real school classroom with a distant microphone.
- Recording in the browser by a teacher, and Google Drive import.
- Several schools using the site at the same time. The load test only reads.
- Sign-up and password emails. The addresses in them are right, but no email was sent.
- Whether teachers find the AI notes useful.
- An attack by an outside security tester.
