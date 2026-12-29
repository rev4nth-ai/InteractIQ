# InteractIQ completion report

Written for the project owner and the technical lead. State on 29 December 2026. Every number was measured on that day unless it says otherwise. Details are in the linked documents.

## Short answer

The remaining work is done, tested, and **live** at `https://ecology-hygiene-quotes-ceiling.trycloudflare.com`. That address is temporary and changes when the tunnel or server restarts. InteractIQ is ready for supervised pilots in friendly schools, not yet for sale.

**What is proven:** on twelve public classes, the right person was marked as the teacher every time. In the eleven that have a transcript with speakers, 97% of the teacher's words and 94% of the students' words were credited correctly. Ten minutes of class take two minutes to analyse.

**What is not proven:** how accurate it is in your classrooms. No school class was recorded, and nobody has checked a recording by ear yet.

**What you must do first:** name an administrator ([how](DEPLOYMENT.md#first-start-with-migration-006)). New accounts now wait for approval, and the only administrator is an automated test account.

## A. Project discovery

**Architecture.** A React website, a FastAPI server, PostgreSQL and private storage at Supabase, an audio pipeline on the CPU (Silero, Cohere Transcribe 2 Nano, ECAPA voice prints, own clustering), and Qwen3.5 2B through Ollama. One recording, one video, or one AI request runs at a time ([ARCHITECTURE.md](ARCHITECTURE.md)).

**What already worked:** upload, analysis, reports with corrections, classrooms, marksheets, materials with search, AI notes, schools, PDF reports, deployment with rollback.

**What two reviews found in it:** 22 security problems and 48 mistakes in numbers and texts. The worst:

- Anyone who registered became a teacher at once.
- A reviewer could replace or delete a class recording.
- A tiny crafted file could fill the server's memory and disk.
- In a lively class the most talkative student was called the teacher, and several students were merged into one voice.
- Uploading a marksheet twice counted every mark twice.
- Waiting time and "no reply" were wrong in most classes.

All 22 security problems are fixed. Of the 48 mistakes, two remain in part: a topic can be marked "revise" on the result of a single question (the page shows the number of questions), and the PDF prints Latin letters only (it says so). The complete picture is in the [audit](INTERACTIQ_CURRENT_STATE_AUDIT.md).

## B. Implementation

| Area | New or improved |
|---|---|
| Voices | Mixed voice groups are taken apart. The teacher is chosen by three clues and marked "unsure" when they disagree. A teacher's own microphone now decides by closeness |
| Transcription | Longer pieces joined in the middle. Skipped speech is heard twice more and kept only if both agree |
| Speed | More than twice as fast, using the processor's matrix units |
| Questions | Check-ins such as "right?" are not counted. Every question shows what it asks for. Waiting time runs from word to word |
| Report page | Plays the sound of each question and voice, asks whether the teacher is right, shows honest counts |
| Evaluation | A page to check a class by ear, accuracy with warnings, repeat analysis that keeps the first report, scoring against transcripts |
| Learning | Class lists, marksheets checked before saving, quizzes with a key, history of changed marks, joining two entries of one child |
| Recording | Recording in the room, not only online. An interrupted recording can be recovered |
| Accounts | Approval, invitations that must be accepted, administrator page with status, use, and activity |
| Video | People in view and possible hand raises, off by default |
| AI | Every check described in section F |
| Protection | Limits on uploads and attempts, documents read in a separate process, browser protection headers, clean-up tool for old recordings |

**Files.** Compared with the version that was live before, 50 files are new, 86 changed, and none was removed. All of them are listed [at the end](#files-of-this-round).

**Database.** Migration 006 adds five tables: `account_requests`, `invitations`, `quiz_item_keys`, `mark_changes`, `activity_log`. It also makes two read rules stricter. Nothing was removed.

**API.** 82 routes ([list](../API_DOCUMENTATION.md)). Changed for callers: `/health` only says "ok", adding a member now sends an invitation, and wrong input is refused with one readable sentence.

**Website.** New pages: check a class by ear, one test with its marks, administration, waiting for approval.

## C. Testing with public classroom recordings

Twelve classes from MIT OpenCourseWare and NPTEL, ten minutes each. All were found on YouTube, and the files were taken from the publisher or its archive under CC BY-NC-SA. **Nothing was downloaded from YouTube.** Titles, addresses, lengths, and permissions of every recording, the method, all outputs, and all problems are in [YOUTUBE_CLASSROOM_EVALUATION.md](YOUTUBE_CLASSROOM_EVALUATION.md).

**Could not be tested:** TESS-India refused automatic downloads, TIMSS needs a personal account, and no public class has a separate teacher microphone or two students with different names in the transcript.

**Before you sell InteractIQ,** let a lawyer look at the licences of these recordings and of the models.

## D. Audio accuracy

| | Eleven public classes |
|---|---|
| Teacher's words credited to the teacher | 97% of 11,014 (91 to 100% by class) |
| Students' words credited to a student | 94% of 6,512 (83 to 98% in classes with real discussion) |
| Students' share of the talk, compared with the transcript | Within about 3 points |
| Word errors | 7 to 29%, including fillers that the transcripts leave out |
| Questions | About 70% found, about 70% right |
| Student replies of 1 to 3 words | 52% credited to a student |

**Human ground truth: none.** The comparison uses the publishers' transcripts, which name the speakers.

**Known weaknesses:** short replies, distant students, noisy group work, a second teacher or guest, overlapping speech, and telling similar student voices apart.

## E. Video

Implemented: people in view, movement, anonymous tracks, possible hand raises with times and links to questions, sound and picture in step. Tested on 431 photos (88% found, 99% right) and three class videos (8 raises reported, all real). Not tested with a fixed classroom camera. Nothing is claimed about attention, feelings, or understanding, and faces are not recognised ([evaluation](VIDEO_INTELLIGENCE_EVALUATION.md)).

## F. Qwen and search

| | |
|---|---|
| Model | Qwen3.5 2B. The 4B version was not clearly better and needs twice the time |
| Memory | Up to 3.7 GB while loaded |
| Time | 19 to 104 s for each request, 140 to 168 s for a quiz |
| Lesson summaries, 4 real classes | 9 of 11 key points right, 2 partly wrong |
| Quizzes | 4 of 18 questions had a wrong or double answer. A second check drops doubtful ones, but 4 of 23 that passed still had one. The teacher now has to mark every right answer |
| Search | 46 of 47 questions find their passage. 16 of 16 unrelated ones find none |

Sorting questions was taken away from the model, because it agreed with my labels in only 54 of 90 cases. Fixed rules reach 73 and need no AI. Teachers have not judged any AI result yet ([details](QWEN_OLLAMA_SETUP.md)).

## G. Students and schools

| Feature | State |
|---|---|
| Classrooms with teachers and reviewers, by invitation | Tested |
| Class lists and marksheets, with a question whenever two names look alike | Tested |
| Quizzes with an answer key, marked automatically | Tested |
| Progress by topic, trend, what to do next | Tested. Needs at least two marked questions before it judges |
| Taught, answered, and understood kept apart | Tested. Only marks count as understood |
| School totals, hidden for classes under 5 students | Tested |
| Student and parent login | Not built, on purpose |

## H. Security and privacy

All 32 tables have row-level security, the browser key can read nothing, storage is private, and login is always on. Every access is checked by classroom. Names from the class list never go to the AI model, and deleted recordings are deleted everywhere or the page says that it failed. Open: naming an administrator, a retention period, and an outside test ([SECURITY_AUDIT.md](SECURITY_AUDIT.md)).

## I. Test results

| | Result |
|---|---|
| Backend tests, laptop | 574 passed, 1 skipped (it needs the body-point model, which is on the server) |
| Backend tests, server | 575 passed |
| Frontend tests | 54 passed |
| Production build | passed |
| Sound, video, search, and AI with real material | sections C to F |
| Load test | section J |
| Live test through the public address | Passed. It found three faults, which were fixed and checked again ([details](TESTING_REPORT.md#live-test)) |

Everything that was not tested is listed in the [testing report](TESTING_REPORT.md#not-tested).

## J. Performance on the 8 GB server

| | |
|---|---|
| Ten minutes of class | 109 to 127 s (0.18 to 0.21 of its length). Before: 254 to 264 s |
| With video | 245 to 274 s |
| Processor | An analysis uses about 60% of the two virtual cores, measured on a two-minute class |
| Memory: sound, video, model | 2.2 GB, 0.24 GB, 3.7 GB, never together |
| Least free memory in all tests | 2.9 GB of 7.6 GB |
| Page data, one person | 1 to 34 ms with a local database. 0.3 to 0.9 s live, because the database is in Tokyo |
| 40 requests at once | Half answered within 0.5 s, or 0.8 s during an analysis. No errors |

AI requests wait until recordings are done. The website stays usable during an analysis.

## K. Deployment

| | |
|---|---|
| Server | `i-09a921c82c56c40f6`, m7i-flex.large, Sydney. Healthy |
| Public address | `https://ecology-hygiene-quotes-ceiling.trycloudflare.com`, answers. **Temporary** |
| Services | API, tunnel, and Ollama active. The tunnel was not restarted, the server was not rebooted, `api.env` is unchanged |
| Database | Connected, migration 006 applied, 32 tables protected. The six older sessions are still there |
| Storage | Connected, private |
| Listening | API and Ollama on the server only. Nothing but SSH is open |
| Disk | 22 of 38 GB free |

Three releases were made on 29 December: the main one, faster database reading, and the corrections from the live test. Each ran all tests on the server first. The very first attempt stopped by itself, because one test failed. The cause was the release script, which is fixed.

**To go back** to the version before this round:

```bash
B=/home/ubuntu/interactiq/backups/web-20261229T152532Z
rsync -a --delete --exclude /data/ $B/ /home/ubuntu/interactiq/web/
sudo systemctl restart interactiq-api
```

Migration 006 can stay, because the older version ignores the new tables. After going back, everyone who registers is a teacher again. The two later steps are kept as `web-20261229T154115Z` and `web-20261229T155345Z`.

The older sessions do not appear on the website, because their report files stayed on the server that was used before.

## L. What is done and what is left

| State | What |
|---|---|
| **Completed, tested, and deployed** | Everything in section B |
| **Deployed but switched off** | Video |
| **Partly completed** | Overlapping speech is marked, not separated. Two teachers in one class are not supported |
| **Blocked** | Permanent address (needs a domain). Google Drive import (needs a client ID). Teacher microphone with real devices (needs recordings) |
| **Needs your classrooms** | Accuracy, recording in the browser, microphone position, hand raises with a fixed camera, usefulness of the AI notes |
| **Not built** | Student and parent login, emails, billing, other languages, scanned documents |

## M. What to do next

1. **Name an administrator** and remove the test account.
2. **Commit the code** to a private repository. It exists only on one laptop and one server.
3. **Get a domain**, so that the address stops changing.
4. **Record three real classes** with consent, one of them with a microphone on the teacher.
5. **Check five minutes of each** with the [annotation guide](HUMAN_ANNOTATION_GUIDE.md). Do not quote percentages to schools before that.
6. **Decide how long recordings are kept**, and set up a daily backup.
7. **Show the AI notes to three teachers.**
8. **Bring server and database into one region.** They are in Sydney and Tokyo, which slows every page.

Reasons and effort are in the [roadmap](IMPLEMENTATION_ROADMAP.md), and what stands between you and a sale is in [COMMERCIAL_READINESS.md](COMMERCIAL_READINESS.md).

## Files of this round

Compared with the previous live version. Server paths start in `src/classroom_analytics/`, website paths in `frontend/src/`.

| | New | Changed |
|---|---|---|
| Server | `api/accounts_db`, `accounts_routes`, `annotation_routes`, `assessment_routes`, `assessments_db`, `documents`, `protection`, `retention`, `files` | `api/access`, `app`, `auth`, `classrooms`, `convert`, `db`, `ingest`, `insights`, `learning_db`, `learning_routes`, `materials`, `pdf_report`, `report_loader`, `review_store`, `sessions`, `speaker_review`, `storage`, `worker`, `cli`, `ground_truth`, `runtime` |
| Pipeline | `hand_raise`, `marksheet`, `question_kinds`, `transcript_eval`, `turns`, `video_frames` | `accuracy_eval`, `asr`, `clustering`, `diarization_policy`, `embeddings`, `learning`, `lesson_analytics`, `metrics`, `p1`, `p4`, `participation`, `questions`, `role_metrics`, `speaker_intelligence`, `teacher`, `teacher_eval`, `teacher_insights`, `timeline`, `vad`, `video_intel`, `word_assign` |
| Website | `adminApi`; components `ClipButton`, `EmailLinkGate`, `Invitations`, `MarksTab`, `QuizEditor`, `SameStudent`; `lib/annotation`, `csvFile`, `turns`; pages `AdminPage`, `AnnotatePage`, `TestPage`, `WaitingPage` | `App`, `api`, `learningApi`, `types`; components `AiPanel`, `AppShell`, `ui`; `lib/AuthProvider`, `auth`, `classCapture`, `recordingStore`; pages `ClassroomPage`, `DashboardPage`, `MonitorPage`, `RegisterPage`, `ReportPage`, `SchoolsPage`, `StartClassPage` |
| Tests | 11 for the server, 2 for the website | 12 for the server |
| Database | `006_platform.sql` | |
| Documents | `COMMERCIAL_READINESS`, `FINAL_PROJECT_COMPLETION_REPORT`, `HUMAN_ANNOTATION_GUIDE`, `PROGRESS_CHECKLIST`, `SECURITY_AUDIT`, `VIDEO_INTELLIGENCE_EVALUATION`, `YOUTUBE_CLASSROOM_EVALUATION` | `ANNOTATION_GUIDE`, `ARCHITECTURE`, `DATASET_PROVENANCE`, `DEPLOYMENT`, `IMPLEMENTATION_ROADMAP`, `INTERACTIQ_CURRENT_STATE_AUDIT`, `QWEN_OLLAMA_SETUP`, `RAG_ARCHITECTURE`, `TESTING_REPORT`, `README`, `API_DOCUMENTATION` |
| Settings and release | | `.env.example`, `pyproject.toml`, `deploy/apply_release.sh` |
