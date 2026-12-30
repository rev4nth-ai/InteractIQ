# InteractIQ current state audit

First written 28 December 2026, updated 30 December 2026 after the review of the Digital ID report. Written for engineers continuing this codebase.

Every status below was checked against source code, test runs, or measurements. The plan is in [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md), the design in [ARCHITECTURE.md](ARCHITECTURE.md), and the routes in [API_DOCUMENTATION.md](../API_DOCUMENTATION.md).

## 1. Summary

InteractIQ takes a classroom recording and reports who spoke and for how long, which questions were asked, how students replied, and how closely the talk matched the lesson plan. Around that it manages classrooms, class lists, marks, quizzes, teaching material, and schools. A small language model on the same server writes notes and quiz drafts. Everything runs on the CPU.

1. **The main numbers are good on public recordings and unproven in real schools.** In eleven public classes, 97% of the teacher's words and 94% of the students' words were credited correctly ([evaluation](YOUTUBE_CLASSROOM_EVALUATION.md)). No recording has been checked by ear yet.
2. **Short student replies are the main weakness.** Of replies with one to three words, about half are credited to a student.
3. **Access is closed by default.** Login is always on, new accounts wait for approval, and invitations must be accepted.
4. **The code is on GitHub. Recordings and reports are not backed up** outside the server and Supabase.

Everything marked "30 December" below was released that day. Details: [DIGITAL_ID_IMPROVEMENT_REPORT.md](DIGITAL_ID_IMPROVEMENT_REPORT.md).

## 2. Status by feature

| Feature | Status | Basis |
|---|---|---|
| Upload, conversion to mono 16 kHz WAV | IMPLEMENTED AND TESTED | API tests, live test |
| Recording in the browser, in a room or online | IMPLEMENTED BUT NOT VALIDATED | Unit tests only. No teacher has used it in a class |
| Google Drive import | IMPLEMENTED BUT NOT VALIDATED | Needs an OAuth client ID that is not configured |
| Speech detection, quiet-speech recovery | IMPLEMENTED AND TESTED | 15 recordings |
| Transcription with word times | IMPLEMENTED AND TESTED | Word errors 7 to 29% against official transcripts, including fillers they leave out |
| Voice grouping, automatic number of voices | IMPLEMENTED AND TESTED | Teacher or student: measured. Student from student: not measurable yet |
| Teacher identification by speaking habits | IMPLEMENTED AND TESTED | Right in 12 of 12 public classes, says when it is unsure |
| Teacher identification by microphone | IMPLEMENTED BUT NOT VALIDATED | 22 of 24 simulated cases right, none wrong. No real pair of recordings |
| Overlapping speech | PARTIALLY IMPLEMENTED | Marked as unclear. Voices are not separated |
| Question detection | IMPLEMENTED AND TESTED | About 70% found and about 70% right on eleven classes |
| Kind of question, by wording | IMPLEMENTED AND TESTED | Agrees with 73 of 90 labels by one person |
| Purpose of a question, nine kinds (30 December) | IMPLEMENTED AND TESTED | Agrees with 50 of 69 labels by one engineer |
| Replies linked to questions (30 December) | IMPLEMENTED AND TESTED | On seven classes 70% of links are right and 70% of replies are found |
| Confidence of each turn (30 December) | IMPLEMENTED AND TESTED | Measured on 8 classes, confirmed on 4 others. Teacher or student only |
| Talk time and participation | IMPLEMENTED AND TESTED | One account of every second, checked by the report itself (30 December) |
| Speaker corrections, repeat analysis | IMPLEMENTED AND TESTED | |
| Corrections of text, questions, and replies (30 December) | IMPLEMENTED AND TESTED | No teacher has used them yet |
| Checking a class by ear, accuracy scores | IMPLEMENTED AND TESTED | No verified annotation exists yet |
| Lesson relevance and concept coverage | EXPERIMENTAL | Words, and meaning when a local model is set up (30 December). No teacher has labelled segments |
| Taught, answered, and understood | IMPLEMENTED BUT NOT VALIDATED | Kept apart. Only marks count as understood |
| PDF, PPTX, DOCX, and text materials | IMPLEMENTED AND TESTED | Text only. Scanned pages are refused |
| Search over materials | IMPLEMENTED AND TESTED | 46 of 47 questions found their passage. 16 of 16 unrelated questions found none |
| Class lists, marksheets, quizzes, mark history | IMPLEMENTED AND TESTED | |
| Topic progress and suggestions | IMPLEMENTED AND TESTED | Fixed rules on real marks |
| AI notes, quizzes, and plans | IMPLEMENTED BUT NOT VALIDATED | Read by the developer. Teachers have not judged them |
| Video: people in view, possible hand raises | EXPERIMENTAL | Off by default. Three public classes ([evaluation](VIDEO_INTELLIGENCE_EVALUATION.md)) |
| Login, approval, invitations, roles | IMPLEMENTED AND TESTED | |
| Schools with totals per classroom | IMPLEMENTED AND TESTED | No names or transcripts |
| Administrator page: status, use, activity | IMPLEMENTED AND TESTED | |
| Student and parent access | NOT IMPLEMENTED | Needs its own consent and privacy design |
| Billing, emails, other languages | NOT IMPLEMENTED | |

## 3. Technology

Python 3.12 on the server and 3.13 locally, PyTorch CPU, Transformers, SpeechBrain, ONNX Runtime (video only), FastAPI, SQLAlchemy, ReportLab; React 19, TypeScript 7, Vite 8, Recharts; Supabase (PostgreSQL, login, private storage); Ollama with Qwen3.5 2B; systemd and Cloudflare on one EC2 host.

The hard constraints hold: there is no Whisper, WhisperX, pyannote, NeMo, ready-made diarizer, cloud speech API, or GPU path in the code.

## 4. Audio pipeline: what is still weak

| Stage | Known weakness |
|---|---|
| Speech detection | Very quiet, distant students |
| Transcription | Noisy group work. Names and technical words |
| Voice prints | A 1.5 s window at a change of speaker holds two voices |
| Grouping | Similar voices are merged, so the number of voices is a minimum |
| Choice of the teacher | Exactly one teacher is named. Two teachers, a guest, or a class without its teacher come out wrong, marked unsure |
| Words to voices | About a third of the replies of one to three words are credited to a student. The others are missed, unclear, or given to the teacher |
| Questions | Questions without a question word, and half sentences |

Nothing links a voice across sessions or to a named student.

## 5. Database and storage

Thirty-two tables, all with row-level security and none writable with a browser key. Migration 006 added `account_requests`, `invitations`, `quiz_item_keys`, `mark_changes`, and `activity_log`, and made two read rules stricter.

- Recordings and reports live in files on the server and are copied to three private buckets. **Losing the server's disk loses the reports,** even though database rows exist.
- Marks, materials, invitations, and the activity log live only in PostgreSQL.
- The API never creates PostgreSQL tables by itself. Migrations must run first.
- Old recordings are removed only when somebody runs the clean-up tool ([DEPLOYMENT.md](DEPLOYMENT.md)).

## 6. API and access control

82 routes under `/api`. See [SECURITY_AUDIT.md](SECURITY_AUDIT.md) for who may do what, what was fixed, and what is open.

## 7. Frontend

24 page files. New in this round: check by ear, one test with its marks, administrator, waiting for approval. The report page plays the sound of each question and voice, and asks whether the right voice is marked as the teacher.

## 8. Tests

| Suite | 28 December | Now |
|---|---|---|
| Backend (pytest) | 252 passed | 660 passed, 1 skipped |
| Frontend (Vitest) | 20 passed | 58 passed |
| Type check and production build | passed | passed |

Tests never load `.env`, so they cannot reach production. No automated test drives a real browser, a real PostgreSQL database, or the real speech models. Those were checked by hand and by the live test. The release script runs the tests on the server before it installs. There is no automatic run after a push.

## 9. Accuracy

Current results: [YOUTUBE_CLASSROOM_EVALUATION.md](YOUTUBE_CLASSROOM_EVALUATION.md). Older figures in this repository (DER 0.15 to 0.30) use labels made from caption times. Those labels count pauses as speech: of the speech the pipeline "missed", 90 to 99% was near-silence. Do not tune to them.

## 10. Performance

| Measurement on the current server | Value |
|---|---|
| 10 minutes of class | 109 to 127 s, 0.18 to 0.21 of its length |
| The same with the released version before | 254 to 264 s |
| 10 minutes with video | 245 to 274 s |
| Most memory: analysis, video, language model | 2.2 GB, 0.24 GB, 3.7 GB. Never at the same time |
| Least free memory during all tests | 2.9 GB of 7.6 GB |
| Processor use during an analysis | About 60% of the two virtual cores |
| Live pages | 0.3 to 0.9 s. The database is in Tokyo, the server in Sydney |

Response times and the live test: [TESTING_REPORT.md](TESTING_REPORT.md).

## 11. Defects found and fixed

### First two rounds

| # | Defect | Evidence | Now |
|---|---|---|---|
| 1 | Accuracy was scored on the human-corrected report | DER fell from 0.336 to 0.0 after a correction | Scores use the automated predictions only |
| 2 | Corrections did not change metrics or questions | Timeline showed 290 s of teacher talk, headline 177 s | All role-dependent figures are recomputed |
| 3 | Saved corrections were re-applied on every load | A relabel merged two students | A correction log is applied exactly once |
| 4 | An empty "verified" annotation was scored | DER 3000 | Verified needs an annotator and a speaker turn |
| 5 | An unedited copy of the prediction could score as perfect | By design of the draft workflow | Scored with a visible warning |
| 6 | Reviewer-marked overlap counted as a false alarm | 0.187 false alarm on a synthetic case | Excluded, as documented |
| 7 | Microphone review turned overlap and unknown speech into student speech | 0.36 s on the stored recording | Stays unattributed |
| 8 | The evaluator counted OVERLAP as a person | Speaker list included `OVERLAP` | Excluded |
| 9 | Timeline construction was quadratic | See section 10 | Linear, identical output on 40 random cases |
| 10 | Deleting a session could report success while audio remained | Storage errors were ignored | Deletion fails visibly and can be retried |
| 11 | Ground truth survived deletion in SQLite | One orphan row | Removed |
| 12 | Enabling video kept the footage despite the discard setting | Code path never deleted it | Footage is deleted after analysis |
| 13 | Any number of analyses could start together | About 2.2 GB each | One at a time by default |
| 14 | Each token check blocked the whole API for up to 20 s | Network call on the event loop | Runs off the event loop; outages return 503 |
| 15 | Lesson terms matched inside words | "he said it again" matched "ai" | Whole-word matching |
| 16 | History page said recordings stay on this computer | Production uploads audio to Supabase | Wording corrected |
| 17 | A replaced server lost sight of existing classrooms | Classrooms were read only from a local file | Read from PostgreSQL as well |
| 18 | The duration check failed on long recordings | 2.2 s of rounding in 49 minutes | Tolerance grows with length |
| 19 | "Offline" analysis asked Hugging Face for model versions | Server log | The server loads models from its cache only |

### Third round

An independent review found 22 security problems ([list](SECURITY_AUDIT.md)) and 48 mistakes in numbers and texts. The ones a teacher would have noticed:

| Defect | Now |
|---|---|
| The most talkative student could be called the teacher | Three clues instead of one, and "unsure" when they disagree |
| Several students were merged into one voice | Mixed voice groups are taken apart |
| Quick answers were counted as overlap and as "no reply" | Turns follow the words |
| Waiting time included the teacher's own talk, later it was always zero | Measured from the last word of the question to the first word of the reply |
| Shares of talk did not add up to 100% | Speech nobody can be named for has its own share |
| An unrelated lesson plan scored up to 82% relevance | Common words no longer count. Unrelated plans score 0% |
| A name such as "Ben" could be matched to "Chen" | Similar names are always asked about |
| Uploading a marksheet twice counted every mark twice | The second one is refused, or replaces the first |
| The teacher's microphone was usually ignored | The voice closest to it wins |
| A search for grammar found the French Revolution | A passage must fit in meaning |
| The AI sorted most real questions wrongly, and every activity idea for parents was lost | Rules sort questions. Ideas are kept |

### Fourth round, 30 December

| Defect | Now |
|---|---|
| The teacher's own "um" became a student with 134 turns | Such groups are dissolved piece by piece |
| Nine students of a 72-minute class were one voice | Groups are checked by whole turns |
| Summary and table showed different talk times | One account for all sections |
| A class without a plan showed 0% relevance | "Lesson objectives not configured" |
| One answer was linked to two questions | It belongs to the last question |
| Cut questions counted twice, quoted ones counted as asked | Joined, and kept apart |
| Every voice was marked uncertain | Only with a reason |

## 12. Older documents

Documents in the root folder other than `README.md`, `API_DOCUMENTATION.md`, and `SUPABASE_SETUP.md` describe earlier states and servers. They are kept as history. Addresses in them no longer work.

## 13. Remaining technical debt

- `result.json` still has a provisional schema.
- One API process holds the job queue and the attempt limits in memory. A second process or server needs a shared queue.
- Session status is written to the remote database about every 0.8 s during analysis.
- Experiment scripts are mixed with operational ones in `scripts/`.
- `torch` 2.11 has a known weakness that does not affect how InteractIQ uses it. Update it with a new speed and accuracy check.
- The PDF prints Latin letters only and says so.
