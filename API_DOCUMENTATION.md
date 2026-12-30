# InteractIQ API

For developers. Every path below starts with `/api`. The table order follows the way a class moves through the platform.

## Signing in and access

- Sign-in is **on unless** `INTERACTIQ_REQUIRE_AUTH` is `0`, `false`, or `no`. Every route except `/health`, `/config`, and `/auth/signup`, `/login`, `/refresh`, and `/recover` needs `Authorization: Bearer <access_token>`.
- The server checks the token's signature and asks Supabase whether it is still valid. That answer is reused for 30 seconds. A user id sent by the browser is never trusted.
- A new account can sign in but **waits for approval**. Until then its lists are empty and it cannot create anything. An administrator approves it, or it accepts an invitation.
- Roles: `admin`, `teacher`, `reviewer`, `student`. Students have no screens yet. A classroom has an owner, teachers, and reviewers. A reviewer reads, listens, annotates, and corrects speakers, but does not upload, delete, or change marks.

| Status | Meaning |
|---|---|
| 401 | Not signed in, or the token is no longer valid |
| 403 | Signed in, but not allowed, or the account is waiting for approval |
| 404 | Not found |
| 409 | Not possible in this state, for example the analysis has not finished or the test already exists |
| 413 | The request is too large |
| 422 | The input is not valid. `detail` is one readable sentence |
| 429 | Too many attempts. `Retry-After` gives the seconds to wait |
| 503 | AI or Drive import is not available |
| 507 | The server is low on disk space |

### Limits

| What | Limit |
|---|---|
| Request body | 2 MB. Annotations 12 MB, documents 25 MB, recordings `INTERACTIQ_MAX_UPLOAD_MB` each |
| Sign-in | 10 per address and email in 5 minutes, 60 per address |
| New accounts | 10 per address in an hour |
| Password emails | 3 per address and email in an hour |
| Per person in an hour | 60 sessions, 40 uploads, 40 analyses, 60 documents, 60 AI requests, 60 invitations, 3,000 clips |
| Waiting analyses per person | 6 |

## Accounts

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{"status": "ok", "auth_required": true}`. Public, so it says nothing else |
| GET | `/config` | Public settings for the browser. No secrets |
| POST | `/auth/signup` | Register with email and password. The address must be confirmed |
| POST | `/auth/login`, `/auth/refresh`, `/auth/logout` | Sign in, renew, sign out |
| POST | `/auth/recover`, `/auth/update-password` | Password email, new password |
| GET | `/auth/me` | Profile, role, `pending`, and the number of open invitations |
| GET | `/invitations` | Invitations for the signed-in address |
| POST | `/invitations/{id}/accept`, `/invitations/{id}/decline` | Answer one |

## Administrator

| Method | Path | Purpose |
|---|---|---|
| GET | `/users` | All accounts, with `pending` |
| POST | `/users/{user_id}/role` | Approve or change a role. The last admin cannot be removed (409) |
| GET | `/admin/status` | Database, storage, AI, disk, memory, failed sessions, waiting accounts |
| GET | `/admin/activity?limit=100` | Who did what, without names or content |
| GET | `/admin/usage` | Recorded and processed hours by month and school |

## Sessions

| Method | Path | Purpose |
|---|---|---|
| POST | `/sessions` | Create one. See the body below |
| GET | `/sessions`, `/sessions/{id}` | List, or read one |
| POST | `/sessions/{id}/recording` | Multipart: `file`, and optionally `mic`, the teacher's own microphone |
| POST | `/sessions/{id}/drive` | Import a Drive file with the user's own permission |
| POST | `/sessions/{id}/analyze` | Queue the analysis. One runs at a time |
| GET | `/sessions/{id}/status` | Progress, and the error if it failed |
| POST | `/sessions/{id}/reanalyse` | Analyse the same recording again as a new session. The first report stays |
| DELETE | `/sessions/{id}` | Delete recording, report, and database rows. Returns 502 and keeps the session if stored files could not be removed |
| POST | `/sources/youtube/inspect` | Read a YouTube address. Nothing is downloaded |
| POST | `/sources/drive/inspect` | Identify a Drive file |

```json
{
  "title": "Year 8 science",
  "source_type": "local_file",
  "consent_recording": true,
  "analyse_video": false,
  "classroom_id": "optional",
  "subject": "Science",
  "lesson_title": "Mammals",
  "topic": "Whales",
  "learning_objectives": ["Identify mammals"],
  "key_concepts": ["whale", "mammal"],
  "syllabus_text": "optional reference text"
}
```

Uploading and analysing need `consent_recording: true`. Video is analysed only when the session asks for it **and** the server allows it (`INTERACTIQ_ENABLE_VIDEO=1`, off by default).

## Reports and corrections

| Method | Path | Purpose |
|---|---|---|
| GET | `/sessions/{id}/report` | `{session, result, disclaimer}` |
| GET | `/sessions/{id}/report.pdf`, `/sessions/{id}/report.md` | The same report as a file |
| GET | `/sessions/{id}/transcript`, `/speakers`, `/lesson`, `/video` | One part of it |
| GET | `/sessions/{id}/audio?start_s=10&end_s=20` | Up to 60 seconds of the class as WAV |
| POST | `/sessions/{id}/lesson` | Set or change the lesson plan of a finished class. The recording is not analysed again |
| POST | `/sessions/{id}/speaker-corrections` | Correct voices, text, questions, and replies |
| GET | `/compare?left_id=&right_id=` | Two sessions side by side |

```json
{
  "replace": false,
  "corrections": [
    {"action": "set_role", "speaker_id": "SPEAKER_02", "role": "teacher"},
    {"action": "reassign_turn", "start_s": 61.2, "end_s": 64.0, "new_speaker_id": "SPEAKER_03"}
  ]
}
```

Each counted question carries a `kind`: `recall`, `understanding`, `application`, or `other`, judged by its wording. Every question also has a `purpose`, one of nine, such as `teacher_knowledge_check` or `administrative`. A `question_type` of `rhetorical`, `reported` (quoted in a story), or `rejected` (by a person) is listed but not counted.

Actions for words and questions:

| Action | Fields |
|---|---|
| `edit_text` | `start_s`, `end_s`, `text`: what was said in this part |
| `set_question` | `question_id`, `verdict` (`confirmed` or `rejected`), and optionally `purpose` |
| `add_question` | `speaker_id`, `start_s`, `end_s`, `text` |
| `set_reply` | `question_id`, `reply` (`replied` or `no_reply`) |

Parts of the report added on 30 December 2026:

| Key | Content |
|---|---|
| `accounting` | Seconds of teacher, student, other voices, overlap, unnamed speech, and silence. `consistent` is false when any figure of the report disagrees, and `disagreements` lists them |
| `timeline[].confidence`, `.certainty` | How often turns like this one had the right role in tests on public classes |
| `speaker_intelligence.profiles[].doubts` | Reasons to check a voice by ear |
| `participation.question_outcomes`, `.exchanges`, `.activity` | What followed each teacher question, who spoke after whom, who spoke when |
| `lesson_analytics.status` | `not_configured` when no topic, objective, or concept was given. All scores are then `null`, not zero |
| `lesson_analytics.concept_evidence` | For each concept: said, explained, discussed, asked about, used in a reply, with times and quotes |

The body of `POST /sessions/{id}/lesson` has `subject`, `lesson_title`, `topic`, `learning_objectives`, `key_concepts`, and `syllabus_text`. The answer says in `comparing_meaning` whether the comparison by meaning is still running; `GET /sessions/{id}/lesson` tells when it is done.

Actions for voices are `set_role`, `merge`, `relabel`, `reassign_turn`, `mark_uncertain`, and `update`. The automated result is never rewritten: corrections are kept in a log, and every number is worked out again from it. `"replace": true` replaces the log, and an empty list with it restores the automated result.

## Annotation and measured accuracy

| Method | Path | Purpose |
|---|---|---|
| GET | `/sessions/{id}/ground-truth` | The saved annotation, or a draft made from the automated turns |
| GET | `/sessions/{id}/ground-truth?blank=1` | An empty draft. Use this for unbiased accuracy |
| POST | `/sessions/{id}/ground-truth` | Save. The answer contains the accuracy |

Accuracy always compares the annotation with the automated result, never with a corrected copy. A `verified` annotation needs the annotator's name and at least one identified turn. Parts marked `OVERLAP` or `UNKNOWN` are left out of the error rate, and warnings say when an annotation started from, or equals, the automated turns. How to annotate: `docs/HUMAN_ANNOTATION_GUIDE.md`.

## Classrooms, students, and marks

| Method | Path | Purpose |
|---|---|---|
| GET, POST | `/classrooms` | List, create |
| GET, DELETE | `/classrooms/{id}` | Read. Delete with everything in it (owner or admin) |
| GET | `/classrooms/{id}/insights` | Trends, topics that need revision, taught next to understood |
| GET, POST | `/classrooms/{id}/members` | List. Invite by email, or change a member's role |
| DELETE | `/classrooms/{id}/members/{user_id}`, `/classrooms/{id}/invitations/{invitation_id}` | Remove, cancel |
| GET, POST | `/classrooms/{id}/students` | List with results. Add one |
| POST | `/classrooms/{id}/students/import` | Add a class list as text: `name, ref` on each line |
| GET, POST, DELETE | `/students/{id}` | Progress. Rename. Delete with all marks |
| POST | `/students/{id}/merge` | Join two entries of one child |
| POST | `/classrooms/{id}/assessments/check` | Check a marksheet. Saves nothing |
| GET, POST | `/classrooms/{id}/assessments` | List. Save a marksheet (CSV) or typed marks |
| GET, DELETE | `/assessments/{id}` | One test with its marks, history, and question statistics. Delete |
| POST | `/assessments/{id}/marks` | Correct marks |
| POST | `/classrooms/{id}/quizzes` | Save a multiple-choice quiz with its key |
| POST | `/assessments/{id}/responses` | Mark answers from the key |
| GET | `/classrooms/{id}/progress.csv` | Results as a spreadsheet |

- An invitation gives the same answer whether or not the address has an account.
- A name that is *similar* to an existing student is never matched silently. The server returns it under `similar`, or refuses with 409, until the request says in `same_as` whether it is the same child.
- A test with the same title and date is refused with 409 unless `on_duplicate` is `replace` or `add`.
- Changing an existing mark needs a `reason`. The old mark, the new mark, the reason, the person, and the time are kept.
- A blank mark means "not assessed". It is never counted as zero.

## Teaching material and AI

| Method | Path | Purpose |
|---|---|---|
| GET, POST | `/classrooms/{id}/materials` | List. Upload a PDF, DOCX, PPTX, TXT, or MD file |
| GET | `/classrooms/{id}/materials/search?q=` | Word search with sources |
| DELETE | `/materials/{id}` | Delete one |
| GET | `/ai/status` | Whether the local model is reachable |
| POST | `/ai/insights` | Ask for one. Returns 202 at once. Poll the next route |
| GET, DELETE | `/ai/insights/{id}` | Read or delete one |
| GET | `/ai/insights?scope_type=session&scope_id=` | All of one session, classroom, or student |

| `kind` | `scope_type` | Also needed |
|---|---|---|
| `lesson_summary`, `teacher_recommendations` | `session` | |
| `ask_materials` | `classroom` | `question` |
| `quiz`, `topic_gap`, `lesson_outline` | `classroom` | `topic` |
| `revision_plan`, `progress_narrative` | `student` | |

AI requests wait while a recording is analysed. Student names are never sent to the model.

## Schools

| Method | Path | Purpose |
|---|---|---|
| GET, POST | `/schools` | List. Create one (InteractIQ admin only) |
| GET | `/schools/{id}` | Totals by classroom. No transcripts, no student names, and no results for classes with fewer than 5 students |
| POST, DELETE | `/schools/{id}/classrooms`, `/schools/{id}/classrooms/{classroom_id}` | Add or remove a classroom |
| POST, DELETE | `/schools/{id}/members`, `/schools/{id}/members/{user_id}` | Invite, change, or remove |
| DELETE | `/schools/{id}/invitations/{invitation_id}` | Cancel an invitation |

The interactive API pages are switched off. Set `INTERACTIQ_API_DOCS=1` on a development machine to see them.
