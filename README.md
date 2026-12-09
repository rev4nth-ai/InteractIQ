# Classroom talk-time analytics (BEA-473)

Offline **CPU-only** CLI: classroom WAV → who talked, for how long, and who asked the questions.

**Mentor:** Vardhan  
**Status:** **P1** — VAD + Cohere Transcribe 2 Nano (clustering / metrics in later phases)

## Quick start

```bash
classroom-analytics analyze path\to\lesson.wav --out-dir outputs
```

Input: **mono 16 kHz WAV** (kept on this laptop only).  
P1 writes under `outputs/<recording_id>/`:

| File | Contents |
|------|----------|
| `vad_segments.json` | Silero speech regions |
| `transcript.jsonl` | Words with `start_s` / `end_s` / `language` |
| `p1_summary.json` | Timings + real-time factor |

Full `result.json` + report arrive in P4–P5.

No GPU. No cloud speech APIs at analyze time. No ready-made diarization.

## Privacy (required)

- Classroom audio **never** leaves the laptop and **must not** be committed.
- Repo holds **anonymous labels only** (`T`, `S1`, …) — see `labels/`.
- Raw audio is deleted when the task ends.
- `.gitignore` blocks `*.wav`, `*.mp3`, `data/raw/`, model caches.

## Docs

| Doc | Purpose |
|-----|---------|
| `DESIGN.md` | Architecture, stage I/O, metrics, provisional JSON |
| `PHASES.md` | P0–P7 implementation plan |
| `schemas/result.provisional.json` | JSON schema (**pending mentor approval**) |

## Setup (fresh laptop)

Requires **Python 3.11+**, ~**8 GB RAM** recommended for Transcribe 2 Nano.

```bash
cd aiready9-11
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

python -m pip install -U pip

# Prefer matching CPU wheels for PyTorch (assignment: no GPU)
pip install "torch==2.11.0+cpu" "torchaudio==2.11.1+cpu" --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[dev]"

classroom-analytics version
classroom-analytics --help
```

### First-time model download (then offline)

The first `analyze` run downloads and caches:

- Silero VAD (`torch.hub` → `snakers4/silero-vad`)
- Cohere Transcribe 2 Nano (`CohereLabs/cohere-transcribe-2.0-nano` via Hugging Face / `transformers`)

After that, analyze should work **offline**. Do not point the tool at cloud speech APIs.

### Example

```bash
# Put your WAV only under data/raw/ (gitignored)
classroom-analytics analyze data/raw/lesson.wav -o outputs --asr-model nano --language en

# If WAV is not already mono 16 kHz:
classroom-analytics analyze data/raw/lesson.wav -o outputs --force-resample

# Auto language prompt (model still may not emit a lang code; we tag unsupported scripts):
classroom-analytics analyze data/raw/lesson.wav -o outputs --language auto
```

### Unsupported languages

Stretches whose transcript is dominated by scripts outside Cohere’s 14 languages (e.g. Hindi Devanagari, Telugu) are labelled `language: "unsupported"` and text is replaced with `<unsupported>` so we do not keep fluent nonsense.

## Layout

```text
src/classroom_analytics/   # package + CLI + P1 pipeline
tests/                     # pytest (no weight download required)
labels/                    # ground-truth templates (no audio)
schemas/                   # provisional result JSON schema
scripts/                   # helper scripts (eval in P6)
reports/                   # checked-in result tables (no audio)
data/raw/                  # local audio only — gitignored
DESIGN.md
PHASES.md
```

## Machine (fill in at hand-in / after timed runs)

| Item | Value |
|------|--------|
| CPU | _TBD_ |
| RAM | _TBD_ |
| OS | Windows / _TBD_ |
| Peak RSS (Nano path) | _TBD_ (expect ~3.5–4 GB class for Nano) |
| RTF (40 min class) | target &lt; 1.0 |

## License / distribution

Private coursework repository. Do not publish audio or identifiable student data.
