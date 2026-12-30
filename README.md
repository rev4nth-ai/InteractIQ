# InteractIQ: classroom intelligence on an ordinary CPU

**Author:** Maddula Revanth Sri
**Organization:** AI Ready School · **Task:** BEA-473

InteractIQ turns a recorded class into a report a teacher can use: who spoke and for how long, which questions were asked, how students replied, and which planned topics were heard. Around that it manages classrooms, class lists, marks, quizzes, teaching material, and schools.

- **CPU only.** No GPU and no cloud speech service.
- **Private AI.** The language model runs on the same machine.
- **Own speaker separation.** No Whisper, pyannote, NeMo, or ready-made diarizer.
- **Honest.** Uncertain speech stays uncertain, and voices are never matched to named students.

It comes as a **command-line tool** for single recordings and as a **web platform** for schools.

**Contents:** [Architecture](#architecture) · [Quick start](#quick-start) · [Command line](#command-line) · [Accuracy](#accuracy) · [Tests](#tests) · [Documentation](#documentation) · [Privacy](#privacy) · [Limits](#known-limits)

---

## Architecture

### The whole system

```mermaid
flowchart TB
    user["Teacher, reviewer, school, administrator"] --> web["Website<br/>React 19, TypeScript, Vite, Tailwind"]
    web -->|HTTPS| tunnel["Cloudflare tunnel"]
    tunnel --> api

    subgraph server["One server, CPU only"]
        api["FastAPI on 127.0.0.1:8000<br/>limits, login, access checks, 82 routes"]
        queue["One heavy job at a time<br/>recordings go before AI"]
        audio["Audio pipeline<br/>own process"]
        mic["Teacher microphone check<br/>own process"]
        video["Video, off by default<br/>own process"]
        docs["Document reader<br/>own process with limits"]
        ollama["Ollama on 127.0.0.1:11434<br/>Qwen3.5 2B and Qwen3 embedding"]
        disk[("Private disk<br/>recordings, reports, corrections")]
        api --> queue
        queue --> audio
        queue --> mic
        queue --> video
        queue --> ollama
        api --> docs
        api --> disk
        audio --> disk
    end

    api --> auth["Supabase Auth"]
    api --> pg[("Supabase PostgreSQL<br/>32 tables, row-level security")]
    api --> bucket[("Supabase Storage<br/>private buckets")]
```

Everything that opens a user's file or loads a large speech model runs in its own process. A crash there cannot stop the website, and its memory is returned when it ends.

### From recording to report

```mermaid
flowchart TB
    subgraph one["1. What was said"]
        direction LR
        rec["Recording<br/>room, online, or file"] --> wav["FFmpeg<br/>mono, 16 kHz"] --> vad["Find speech<br/>Silero VAD"] --> asr["Transcribe with times<br/>Cohere Transcribe 2 Nano"] --> quiet["Recover quiet and<br/>skipped speech"]
    end
    subgraph two["2. Who said it"]
        direction LR
        emb["Voice prints<br/>SpeechBrain ECAPA"] --> clus["Group voices, take<br/>mixed groups apart"] --> role["Choose<br/>the teacher"] --> words["Give words<br/>to voices"]
    end
    subgraph three["3. What it means"]
        direction LR
        quest["Questions, replies,<br/>waiting time"] --> res["result.json"] --> extra["Microphone, lesson,<br/>participation, video"] --> rep["Web report, PDF,<br/>Markdown, CSV"]
    end
    one --> two --> three
```

| Step | How it works | Code in `pipeline/` |
|---|---|---|
| Find speech | Silero VAD, then a second search for quiet speech | `vad.py`, `speech_recovery.py` |
| Transcribe | 28 s pieces that overlap by 4 s and are joined in the middle. Skipped speech is heard twice more and kept only if both passes agree | `asr.py` |
| Voice prints | ECAPA on 1.5 s windows every 0.75 s. Uses the matrix units (AMX) of newer Intel server processors | `embeddings.py`, `../runtime.py` |
| Group voices | Own average-linkage clustering with an automatic number of voices, checked again by whole turns. Short sounds that fit nobody stay unclear | `clustering.py`, `voice_turns.py` |
| Choose the teacher | Share of talk, share of exchanges, and questions asked. "Unsure" when the clues disagree | `teacher.py` |
| Teacher microphone | Optional. The voice closest to it is the teacher, confirmed by voice print | `../api/speaker_review.py` |
| Words to voices | By time, then each sentence stays with one voice | `word_assign.py` |
| Questions | Fixed rules. What a question asks for is judged by its wording, and every teacher question gets one outcome | `questions.py`, `question_kinds.py`, `replies.py` |
| Numbers | One account of every second, waiting time from word to word | `accounting.py`, `metrics.py`, `participation.py` |
| Lesson | Planned terms and objectives compared with what was said, by words and by meaning. The plan can be added after the class | `lesson_analytics.py`, `lesson_evidence.py`, `../api/lesson_meaning.py` |
| Video | People in view and possible hand raises from body points (RTMO-s). No face recognition | `video_intel.py`, `hand_raise.py` |

### Corrections and accuracy

```mermaid
flowchart LR
    raw["Automated result<br/>never rewritten"] --> show["Report shown<br/>to the teacher"]
    log["Correction log"] --> show
    raw --> score["Accuracy"]
    ear["Annotation by a person<br/>who listened"] --> score
```

A correction changes every number on the page, but never the automated result. Accuracy is always measured on the automated result, so correcting a report cannot improve its score.

### AI and document search

```mermaid
flowchart LR
    up["PDF, PPTX, DOCX, text"] --> read["Text by page"]
    read --> pass["Passages of 160 words"]
    pass --> vec["Embeddings"]
    ask["Question or topic"] --> find["Passages of this classroom<br/>that fit in meaning"]
    vec --> find
    find -->|nothing fits| no["Say so, do not<br/>ask the model"]
    find --> qwen["Qwen writes JSON<br/>with source numbers"]
    facts["Numbers and advice<br/>from Python rules"] --> qwen
    qwen --> chk["Checks: sources, numbers,<br/>repeats, quiz answers"]
    chk --> out["Answer with sources"]
```

1. **Python calculates, the model explains.** Talk time, marks, trends, and advice never come from the model.
2. Statements without a valid source, or with a number that is not in the evidence, are removed.
3. Names from the class list are never sent to the model.
4. Quiz answers can still be wrong, so the teacher has to mark the right answer before a quiz is saved.

### Data

| Data | Kept in | Copy |
|---|---|---|
| Recordings, transcripts, reports, corrections, annotations | Private server disk | Supabase Storage and PostgreSQL |
| Classrooms and members | Server file and PostgreSQL | |
| Accounts, invitations, students, marks, mark history, materials, AI notes, schools, activity log | PostgreSQL | |

| Area | Tables |
|---|---|
| People | `profiles`, `account_requests`, `invitations`, `activity_log` |
| Classrooms and schools | `classrooms`, `classroom_members`, `schools`, `school_members`, `school_classrooms` |
| Sessions and analysis | `classroom_sessions`, `recording_metadata`, `processing_jobs`, `speaker_profiles`, `speaker_embeddings`, `transcript_segments`, `speaker_attributions`, `detected_questions`, `talk_time_metrics`, `learning_effectiveness_metrics`, `video_analysis`, `generated_reports` |
| Review | `speaker_corrections`, `ground_truth_annotations` |
| Learning | `students`, `assessments`, `assessment_items`, `assessment_scores`, `quiz_item_keys`, `mark_changes` |
| Material and AI | `materials`, `material_chunks`, `ai_insights` |

On a computer without Supabase, a local SQLite file replaces PostgreSQL. The tables come from [`db/migrations/`](db/migrations).

### Access

```mermaid
flowchart LR
    req["Request"] --> lim["Size and<br/>attempt limits"] --> tok["Supabase<br/>token check"] --> app["Account<br/>approved?"] --> room["Access to this<br/>classroom?"] --> ok["Answer"]
```

| Role | Can do |
|---|---|
| Waiting account | Only answer invitations |
| Classroom owner, invited teacher | Everything in that classroom |
| Reviewer | Read, listen, annotate, and correct voices |
| School administrator, coordinator | Totals only. No names, no transcripts |
| Platform administrator | Everything, plus accounts and the activity log |

The API connects to the database as its owner, so its own access checks are the protection. Row-level security additionally blocks direct use of the database from a browser.

### Website

| Pages | Purpose |
|---|---|
| `/start`, `/monitor`, `/processing` | Record in the room, record an online class or a YouTube tab, upload a file, follow the analysis |
| `/report`, `/compare`, `/sessions` | Report with sound, corrections, PDF; comparison; history |
| `/annotate` | Check a class by ear |
| `/classrooms`, `/students`, `/tests` | Class lists, marks, quizzes, materials, progress |
| `/schools`, `/admin`, `/profile` | School totals, approval and system status, own account |

### Project layout

```text
src/classroom_analytics/
  cli.py              command line
  pipeline/           audio, video, questions, marks, scoring
  api/                FastAPI: access, sessions, worker, learning, AI, documents
frontend/src/         pages, components, recording in the browser
db/migrations/        PostgreSQL tables and row-level security
deploy/               release script with tests, backup, and automatic restore
tests/                backend tests
docs/                 architecture, evaluation, security, guides
scripts/              helpers and experiments
labels/, schemas/     label templates and result format (no audio)
reports/, results/, deliverables/   documents and results of version 1
```

More detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and all routes in [`API_DOCUMENTATION.md`](API_DOCUMENTATION.md).

---

## Quick start

**You need** Python 3.11 or newer, 8 GB of memory (16 GB is comfortable), and for the website FFmpeg and Node.js.

```bash
git clone https://github.com/rev4nth-ai/InteractIQ.git
cd InteractIQ
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Windows. On Linux and macOS: source .venv/bin/activate

pip install "torch==2.11.0+cpu" "torchaudio==2.11.1+cpu" --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[api,video,dev]"
```

The first analysis downloads the speech models. After that, everything runs on your machine.

### Website on your own computer

Switch the login off for this, and only on a private computer without real classes:

```bash
$env:INTERACTIQ_REQUIRE_AUTH = "0"    # Linux and macOS: export INTERACTIQ_REQUIRE_AUTH=0
interactiq-api
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. All settings are explained in [`.env.example`](.env.example). For Supabase see [`SUPABASE_SETUP.md`](SUPABASE_SETUP.md), for the AI model [`docs/QWEN_OLLAMA_SETUP.md`](docs/QWEN_OLLAMA_SETUP.md), and for a server [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## Command line

The input is a mono 16 kHz WAV file. `--force-resample` converts other WAV files.

```bash
# Analyse a class
classroom-analytics analyze lesson.wav -o outputs --device cpu --force-resample

# With the teacher's own microphone
classroom-analytics analyze lesson.wav -o outputs --teacher-mic teacher.wav

# Score a report against a transcript that names the speakers
classroom-analytics score-transcript outputs/<id>/result.json transcript.vtt
```

| Option | Default | Values |
|---|---|---|
| `--asr-model` | `nano` | `nano`, `full` |
| `--language` | `en` | A language, or `auto`. Only English was tested |
| `--speaker-count` | `auto` | `auto`, `fixed2`, `oracle` |
| `--teacher-rule` | `T1+T2` | `T1` (talk), `T2` (questions), `T1+T2` (all clues) |

`outputs/<id>/` then holds `result.json` with all results, `report.md` and `report.html`, and the steps in between: `vad_segments.json`, `transcript.jsonl`, `speakers.json`, `timeline.json`, `roles.json`.

---

## Accuracy

Measured on 29 December 2026 on public university classes, ten minutes of each:

| | Result |
|---|---|
| Right person marked as the teacher | 12 of 12 classes |
| Teacher's words credited to the teacher | 97% |
| Students' words credited to a student | 94% |
| Student replies of one to three words credited to a student | 52% |
| Questions | about 70% found, about 70% of those right |
| Time for 10 minutes of class, on 2 virtual cores with AMX | about 2 minutes |

The percentages come from the eleven classes whose official transcripts name the speakers. **No school class has been checked by ear yet**, so these figures say nothing about your classrooms. Method and recordings: [`docs/YOUTUBE_CLASSROOM_EVALUATION.md`](docs/YOUTUBE_CLASSROOM_EVALUATION.md).

<details>
<summary>Results of version 1 (historical)</summary>

Three labelled English classroom recordings (A/B/C, 600 s window). DER-like is a frame collar metric (**not** NIST DER).
The labels follow caption timing and count pauses as speech, so these figures are a rough reference, not verified accuracy.

| Recording | Speakers pred/gt | DER-like | Teacher talk \|err\| | Notes |
|-----------|------------------|----------|----------------------|-------|
| A | 1/1 | 0.146 | ~62 s | Single-speaker config preserved |
| B | 2/3 | 0.287 | ~81 s | 24.4 s of predicted student talk, about 5 s of it correct |
| C | 2/2 | 0.300 | ~35.8 s | Speakers preserved; talk error improved |

Performance remains ASR-bound on CPU. Real-time factor &lt; 1 on ~40-minute lessons is **not** claimed under Nano + word timestamps.

</details>

---

## Tests

```bash
pytest -q                 # 575 tests. One is skipped without the body-point model
cd frontend
npm test                  # 54 tests
npm run build
```

The tests never read `.env`, so they cannot reach a real database or model. Results: [`docs/TESTING_REPORT.md`](docs/TESTING_REPORT.md).

---

## Documentation

| To learn about | Read |
|---|---|
| The latest round of work, in one place | [`docs/FINAL_PROJECT_COMPLETION_REPORT.md`](docs/FINAL_PROJECT_COMPLETION_REPORT.md) |
| What works and what does not | [`docs/INTERACTIQ_CURRENT_STATE_AUDIT.md`](docs/INTERACTIQ_CURRENT_STATE_AUDIT.md) |
| How accurate it is on public classes | [`docs/YOUTUBE_CLASSROOM_EVALUATION.md`](docs/YOUTUBE_CLASSROOM_EVALUATION.md) |
| Checking a class by ear | [`docs/HUMAN_ANNOTATION_GUIDE.md`](docs/HUMAN_ANNOTATION_GUIDE.md) |
| Security and privacy | [`docs/SECURITY_AUDIT.md`](docs/SECURITY_AUDIT.md) |
| How it fits together | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| Local AI | [`docs/QWEN_OLLAMA_SETUP.md`](docs/QWEN_OLLAMA_SETUP.md), [`docs/RAG_ARCHITECTURE.md`](docs/RAG_ARCHITECTURE.md) |
| Installing a release | [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) |
| Test results | [`docs/TESTING_REPORT.md`](docs/TESTING_REPORT.md) |
| What comes next | [`docs/IMPLEMENTATION_ROADMAP.md`](docs/IMPLEMENTATION_ROADMAP.md) |

### Version 1 documentation package

Written for the first version, the command-line tool:

| Path | Description |
|------|-------------|
| [`deliverables/documentation/InteractIQ_Technical_Documentation.pdf`](deliverables/documentation/InteractIQ_Technical_Documentation.pdf) | Full engineering PDF |
| [`deliverables/documentation/InteractIQ_Technical_Documentation.docx`](deliverables/documentation/InteractIQ_Technical_Documentation.docx) | Editable Word source |
| [`deliverables/documentation/InteractIQ_Architecture.md`](deliverables/documentation/InteractIQ_Architecture.md) | Architecture & pipeline |
| [`deliverables/documentation/InteractIQ_Developer_Guide.md`](deliverables/documentation/InteractIQ_Developer_Guide.md) | Setup & CLI |
| [`deliverables/documentation/InteractIQ_Evaluation_Report.md`](deliverables/documentation/InteractIQ_Evaluation_Report.md) | Evaluation & limitations |
| [`deliverables/documentation/README.md`](deliverables/documentation/README.md) | Docs index |

Also useful: [`DESIGN.md`](DESIGN.md), [`FAILURES.md`](FAILURES.md), [`schemas/result.provisional.json`](schemas/result.provisional.json), `reports/`, `results/`.

---

## Privacy

This repository is public.

- **Never commit** classroom recordings, transcripts of real classes, or student data.
- `.gitignore` keeps out audio, `.env` files, model caches, session data, and `outputs/`.
- Recordings can contain children's voices. Get written consent before you record.
- Video is off by default, and the footage is deleted after counting.
- Check before you push: `python scripts/check_privacy.py`

---

## Known limits

1. Short, quiet, or distant student replies are often missed or credited to the teacher.
2. Overlapping speech is marked, not separated.
3. Only one teacher per class is supported. A guest is counted as a student.
4. The number of student voices is a minimum, because similar voices are merged.
5. Only English was tested.
6. AI notes and quizzes need a teacher's check.
7. A computer without AMX can need several times the length of the class.

---

## License and use

Built for AI Ready School coursework (BEA-473). Proprietary, see `pyproject.toml`.
Do not publish identifiable student audio or personal classroom data with this repository.
