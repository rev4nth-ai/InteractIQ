# InteractIQ architecture

Written for engineers. Date: 29 December 2026. This replaces the root `CURRENT_ARCHITECTURE.md`, which is kept as history. Routes are listed in [API_DOCUMENTATION.md](../API_DOCUMENTATION.md).

## Overview

```text
Browser (React)
  -> Cloudflare tunnel -> FastAPI on 127.0.0.1:8000
       protection  size limits, attempt limits, browser protection headers
       auth        Supabase token check, then approval, then classroom access
       sessions    recordings and reports on private disk, copied to Supabase
       learning    students, marks, quizzes, materials, insights, schools in PostgreSQL
       one job at a time
         audio job     -> child process: classroom_analytics.cli
         microphone    -> child process: finds the voice closest to the teacher's own microphone
         video job     -> child process: pipeline.video_intel (off by default)
         AI job        -> Ollama on 127.0.0.1:11434 (Qwen)
       documents   -> child process with memory and time limits
```

Everything that opens a file from a user, or loads a large model, runs in its own process. A crash there cannot stop the website, and its memory is returned when it ends.

## Main rules

1. **Python calculates, the model explains.** Talk time, marks, and trends never come from the language model.
2. **One heavy job at a time.** Audio, video, and AI share `worker.JOB_SLOTS`, because their memory does not fit together in 8 GB. The language model is unloaded before audio analysis starts, and AI requests wait while a recording waits.
3. **Text stays on the server.** The AI client accepts only loopback addresses and refuses cloud model tags.
4. **A voice is not a student.** Speaker groups are anonymous. No table links them to a named student.
5. **The automated result is never rewritten.** Corrections and annotations are stored next to it. Accuracy is measured on the automated result only.
6. **Unsure stays unsure.** Speech that nobody can attribute is counted as "unknown", and the report says when the teacher or the number of voices is uncertain.

## Audio pipeline

| Step | How | File |
|---|---|---|
| Find speech | Silero VAD, plus a second search for quiet speech | `vad.py`, `speech_recovery.py` |
| Transcribe | Cohere Transcribe 2 Nano in 28 s pieces that overlap by 4 s and are joined in the middle | `asr.py` |
| Speech that was skipped | Heard twice more with different cuts. Words are added only when both agree | `asr.py` |
| Voice prints | SpeechBrain ECAPA on 1.5 s windows every 0.75 s. Uses the matrix units of newer Intel servers when present | `embeddings.py`, `runtime.py` |
| Group voices | Own average-linkage clustering, automatic number of voices | `clustering.py` |
| Take mixed groups apart | A group that holds two steady, different voices is split. Single windows move to the nearest voice | `clustering.py` |
| Check groups by whole turns | A group whose turns do not sound like one person is split again. This matters in long classes | `voice_turns.py` |
| Choose the teacher | Share of talk, share of exchanges, and questions asked. Unsure when they disagree | `teacher.py` |
| Settle short pieces | Groups of short sounds are dissolved. Each piece joins a voice it clearly fits, stays with "students not told apart" (`SX`), or is unclear (`UNKNOWN`). Every turn gets a measured confidence | `voice_turns.py`, `p3.py` |
| Words to voices | By time, then each sentence is kept with one voice. Sound without words is not counted as a speaker | `word_assign.py` |
| Questions and replies | Text rules on whole turns. Check-ins such as "right?" are listed but not counted. What a question asks for is judged by its wording | `questions.py`, `turns.py`, `question_kinds.py` |
| Replies | One outcome for each teacher question: answered, answered later, several students, overlapping, asked again, teacher went on, or nothing heard | `replies.py` |
| Numbers | One account of every second, waiting time from word times | `accounting.py`, `metrics.py`, `participation.py` |
| Lesson | Plan against words, then by meaning with the local embedding model when no recording waits | `lesson_analytics.py`, `lesson_evidence.py`, `../api/lesson_meaning.py` |

Report sections are rebuilt each time a report is opened (0.3 s for 72 minutes), from the stored predictions, corrections, and lesson plan. Stored files are not changed by that.

## Code map

| Area | Files |
|---|---|
| Audio pipeline | `src/classroom_analytics/pipeline/` |
| Role-dependent recomputation | `pipeline/role_metrics.py` |
| Lesson terms and coverage | `pipeline/lesson_analytics.py` |
| Marks and topic progress | `pipeline/learning.py`, `pipeline/marksheet.py` |
| Teaching trends and suggestions | `pipeline/teacher_insights.py` |
| Video | `pipeline/video_intel.py`, `hand_raise.py`, `video_frames.py` |
| Scoring against annotations and transcripts | `pipeline/accuracy_eval.py`, `transcript_eval.py` |
| Sign-in, access, limits | `api/auth.py`, `access.py`, `protection.py` |
| Accounts, invitations, activity log | `api/accounts_db.py`, `accounts_routes.py` |
| Report files and corrections | `api/review_store.py`, `report_loader.py` |
| Annotation, listening, repeat analysis | `api/annotation_routes.py` |
| Marks and quizzes | `api/assessments_db.py`, `assessment_routes.py` |
| Classrooms, materials, schools, AI requests | `api/learning_db.py`, `learning_routes.py` |
| Document reading and search | `api/documents.py`, `materials.py` |
| Ollama client, prompts, checks | `api/llm.py`, `insights.py` |
| Deleting old recordings | `api/retention.py` |
| Pages | `frontend/src/pages/` |

## Where data lives

| Data | Source of truth | Copy |
|---|---|---|
| Recordings, transcripts, reports, corrections, annotations | Private server disk | Supabase Storage and tables |
| Classrooms and members | `classrooms.json` plus PostgreSQL | A replaced server reads them from PostgreSQL |
| Accounts, invitations, students, marks, mark history, materials, insights, schools, activity log | PostgreSQL | none |

Reports made on an older server stay on that server's disk. They do not appear on a new one, even though their database rows exist.

## Access

| Role | Can do |
|---|---|
| Waiting account | Nothing, except answer invitations |
| Classroom owner, or invited teacher | Everything in that classroom |
| Reviewer | Read that classroom, including names and marks. Listen, annotate, and correct voices |
| School administrator or coordinator | Totals for linked classrooms. No names, no transcripts |
| Platform administrator | Everything, plus accounts and the activity log |

The API connects as the database owner, so row-level security does not limit it. The checks in `access.py` and the route files are the protection. Row-level security blocks direct use of the database with browser keys.

## Distance to the database

The server is in Sydney and the database in Tokyo. One trip takes 105 ms, so the number of trips decides how fast a page is. `db.read_session()` needs one trip for each question. A normal session needs four, and is used only for writing. `tests/test_database_trips.py` stops anyone from writing in a reading session.

## Learning evidence

The classroom page keeps three things apart for each topic: what the teacher said, what students said, and what marks show. Only marks count as understanding. A topic needs two marked items per student, or three students per class, before it gets a verdict. A blank mark is missing, not zero.
