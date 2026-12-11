# InteractIQ — Offline Classroom Talk-Time Analytics

**Author:** Maddula Revanth Sri  
**Organization:** AI Ready School · **Task:** BEA-473  

InteractIQ is an offline, **CPU-only** Python CLI that turns a classroom recording into structured interaction analytics:

- How much the **teacher** spoke  
- How much **students** spoke  
- How many **questions** each side asked  

No GPU. No cloud speech APIs during analysis. Audio stays on the local machine.

---

## What was built

| Capability | Implementation |
|------------|----------------|
| Speech activity | Silero VAD |
| Transcription + word timestamps | Cohere Transcribe 2 Nano (default) |
| Speaker embeddings | SpeechBrain ECAPA |
| Speaker grouping | Custom average-linkage clustering + MCS + gated peel |
| Teacher / student roles | Custom T1 / T2 heuristics |
| Quiet-speech recovery | ASR-word + energy-gap fill |
| Questions | Precision-oriented text heuristics |
| Outputs | `result.json` + one-page Markdown/HTML report |
| Evaluation | Offline scoring vs ground-truth labels |

Package entrypoint: `classroom-analytics` (`src/classroom_analytics/`).

---

## Quick start

**Requirements:** Python 3.11+, ≥ 8 GB RAM (16 GB comfortable), Windows / macOS / Linux.

```bash
cd aiready9-11
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

python -m pip install -U pip
pip install "torch==2.11.0+cpu" "torchaudio==2.11.1+cpu" --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[dev]"

classroom-analytics version
pytest -q
```

First `analyze` may download models into the local Hugging Face / torch.hub caches. After that, inference is local-only.

---

## Usage

Input: **mono 16 kHz WAV** (never commit classroom audio).

```bash
# Analyze a lesson
classroom-analytics analyze path/to/lesson.wav -o outputs --device cpu

# Optional: resample non-conforming WAV locally
classroom-analytics analyze path/to/lesson.wav -o outputs --force-resample

# Score against labels
classroom-analytics eval outputs/<id>/result.json --labels-dir labels -o results/<id>
```

### Useful options

| Flag | Default | Meaning |
|------|---------|---------|
| `--asr-model` | `nano` | `nano` or `full` |
| `--language` | `en` | ASR language, or `auto` |
| `--asr-mode` | `full_file` | `full_file` \| `per_segment` \| `auto` |
| `--speaker-count` | `auto` | `auto` \| `fixed2` \| `oracle` |
| `--teacher-rule` | `T1+T2` | `T1` \| `T2` \| `T1+T2` |

---

## Outputs

Under `outputs/<recording_id>/`:

| File | Contents |
|------|----------|
| `result.json` | Metrics, speakers, timeline, words, questions |
| `report.md` / `report.html` | One-page human-readable summary |
| `vad_segments.json` | Speech intervals |
| `transcript.jsonl` | Words + timestamps |
| `speakers.json` / `timeline.json` | Diarization timeline |
| `roles.json` | Teacher / student assignment |

---

## Evaluation snapshot (final system)

Three labelled English classroom recordings (A/B/C, 600 s window). DER-like is a frame collar metric (**not** NIST DER).

| Recording | Speakers pred/gt | DER-like | Teacher talk \|err\| | Notes |
|-----------|------------------|----------|----------------------|-------|
| A | 1/1 | 0.146 | ~62 s | Single-speaker config preserved |
| B | 2/3 | 0.287 | ~81 s | Student talk recovered ≈ **24.4 s** |
| C | 2/2 | 0.300 | ~35.8 s | Speakers preserved; talk error improved |

**Tests:** 134 passed.

Performance remains ASR-bound on CPU. Real-time factor &lt; 1 on ~40-minute lessons is **not** claimed under Nano + word timestamps.

---

## Documentation package

Polished technical docs (keep these in git):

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

## Privacy (important for a public repo)

- **Do not** commit classroom recordings or any `*.wav` / audio files.  
- `.gitignore` blocks audio, model caches, `outputs/`, and large generated videos.  
- Reports and JSON do **not** embed audio.  
- Classroom audio may include minors — keep it local only.  
- Optional check: `python scripts/check_privacy.py`

---

## Project layout

```text
src/classroom_analytics/   # CLI + pipeline
tests/                     # pytest suite
labels/                    # ground-truth templates + eval labels (no audio)
schemas/                   # provisional result JSON schema
reports/                   # evaluation & performance write-ups
results/                   # scored eval artifacts
deliverables/documentation # PDF / DOCX / Markdown docs + figures
scripts/                   # helpers (privacy check, docs rebuild, eval)
```

---

## Known limitations

1. Quiet / far-field student speech can still be missed.  
2. Overlap and short turns challenge embedding windows.  
3. Speaker count can under-estimate (e.g. B: 2 vs 3).  
4. Question scores depend on transcript punctuation and label definitions.  
5. CPU ASR dominates runtime.

---

## License / use

Built for AI Ready School coursework (BEA-473).  
Do not publish identifiable student audio or personal classroom data with this repository.
