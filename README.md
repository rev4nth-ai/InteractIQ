# Classroom talk-time analytics (BEA-473)

Offline **CPU-only** CLI: classroom WAV → who talked, for how long, and who asked the questions.

**Mentor:** Vardhan  
**Status:** **P7 hand-in polish** — full P0–P6 pipeline; measure RTF on your 40‑minute WAVs before submit (`HANDIN.md`).

## One command

```bash
classroom-analytics analyze data/raw/lesson.wav -o outputs
```

Input: **mono 16 kHz WAV** (laptop only — never commit).  
Output under `outputs/<recording_id>/`:

| File | Contents |
|------|----------|
| `result.json` | Provisional shared metrics JSON (mentor schema **PENDING**) |
| `report.md` / `report.html` | One-page teacher report (**no audio embedded**) |
| `vad_segments.json` | Silero speech regions |
| `transcript.jsonl` | Words + timestamps + language |
| `speakers.json` / `timeline.json` | Clustering provenance + `SPK_xx` segments |
| `roles.json` | Teacher ID (T1/T2) |
| stage `p*_summary.json` | Timings / RTF helpers |

```bash
classroom-analytics eval outputs/lesson/result.json --labels-dir labels -o results
```

## Machine used (this build laptop)

| Item | Value |
|------|--------|
| CPU | 12th Gen Intel Core i5-12500H (12 cores / 16 threads) |
| RAM | 15.7 GB |
| OS | Windows 10/11 (build 26320) |
| Python | 3.13.9 |
| PyTorch | 2.11.0+cpu (CUDA disabled) |
| Default ASR | Cohere Transcribe 2 **Nano** (450M) |
| Peak RSS (Nano) | ~3.5–4 GB class (fill exact peak after your timed run) |
| RTF (40 min class) | **Target &lt; 1.0** — record wall-clock/`p1_summary.json` realtime_factor after a full run |

CPU thread cap: default `min(4, logical CPUs)` via `classroom_analytics.runtime` (reduces OpenMP oversubscription).

**Do not use Transcribe 2 (2B) on this machine unless you accept ~13 GB-class RAM.** Prefer Nano for hand-in RTF.

## Setup (fresh laptop)

Requires **Python 3.11+**, **≥ 8 GB RAM** (16 GB comfortable).

```bash
cd aiready9-11
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

python -m pip install -U pip
pip install "torch==2.11.0+cpu" "torchaudio==2.11.1+cpu" --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[dev]"

classroom-analytics version
classroom-analytics --help
pytest -q
```

### First-time model download (then offline)

First `analyze` caches locally:

- Silero VAD (`torch.hub` → `snakers4/silero-vad`)
- Cohere Transcribe 2 Nano (`CohereLabs/cohere-transcribe-2.0-nano`)
- SpeechBrain ECAPA (`speechbrain/spkrec-ecapa-voxceleb`)

After cache warmup, runs must work **without cloud speech APIs**. No GPU. No pyannote / NeMo / WhisperX diarize.

### Useful flags

```bash
classroom-analytics analyze data/raw/lesson.wav -o outputs --asr-model nano --language en
classroom-analytics analyze data/raw/lesson.wav -o outputs --force-resample
classroom-analytics analyze data/raw/lesson.wav -o outputs --skip-asr --speaker-count auto
classroom-analytics analyze data/raw/lesson.wav -o outputs --speaker-count fixed2   # ablation A1
classroom-analytics analyze data/raw/lesson.wav -o outputs --teacher-rule T1+T2 --labels-dir labels
```

## Privacy

- Audio stays on the laptop; **never** commit or push recordings.
- Repo: anonymous labels only (`labels/`).
- `.gitignore` blocks `*.wav`, `data/raw/`, model caches, `outputs/`.
- **Delete raw audio when the task ends.**
- Check: `python scripts/check_privacy.py`

## Ablations & failures

- **A1 (required):** `--speaker-count auto` vs `fixed2` — method stored in `result.json` → `meta.methods.speaker_count`.
- **A2:** `--teacher-rule T1|T2|T1+T2` (+ `--labels-dir` → `teacher_ablation_a2.json`).
- Failure modes: [`FAILURES.md`](FAILURES.md).

## Docs

| Doc | Purpose |
|-----|---------|
| [`DESIGN.md`](DESIGN.md) | Architecture (before coding) + changelog |
| [`PHASES.md`](PHASES.md) | P0–P7 plan |
| [`HANDIN.md`](HANDIN.md) | Submission checklist |
| [`FAILURES.md`](FAILURES.md) | Three failure cases |
| `schemas/result.provisional.json` | JSON schema (pending mentor) |

## Layout

```text
src/classroom_analytics/   # CLI + offline pipeline
tests/                     # unit tests (no weight download required)
labels/                    # ground-truth templates (no audio)
schemas/                   # provisional JSON + eval smoke fixture
scripts/                   # evaluate.py, check_privacy.py
results/                   # eval tables (no audio)
reports/                   # optional checked-in summary tables
data/raw/                  # local WAVs only — gitignored
DESIGN.md  PHASES.md  HANDIN.md  FAILURES.md
```

## Ground rules (assignment)

| Allowed | Forbidden |
|---------|-----------|
| Silero VAD, Cohere Transcribe 2, SpeechBrain ECAPA embeddings | Cloud speech APIs, GPU/Colab |
| Own clustering / teacher ID / word attach / questions / metrics | pyannote, NeMo, WhisperX diarize, “diarize” Transcribe variants |
| Private repo, labels only | Public audio, student names |

## License / distribution

Private coursework repository. Do not publish audio or identifiable student data.
