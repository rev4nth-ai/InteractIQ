# InteractIQ — Developer Guide

**Author:** Maddula Revanth Sri  
**CLI package:** `classroom-analytics`  
**Python:** ≥ 3.11  
**Verified against:** `src/classroom_analytics/cli.py`, `pyproject.toml`, `README.md`

---

## 1. Prerequisites

| Requirement | Notes |
|-------------|-------|
| Python 3.11+ | Project tested on 3.13 in hardware notes |
| RAM | ≥ 8 GB (16 GB comfortable) |
| Disk | Space for HF / torch.hub model caches |
| OS | Windows / macOS / Linux |
| Network | Only for first-time model download |

**Hard constraints:** CPU-only inference; no GPU; no cloud speech APIs during analysis.

---

## 2. Installation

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

Dependencies (from `pyproject.toml`): `typer`, `rich`, `numpy`, `soundfile`, `torch`, `torchaudio`, `transformers`, `speechbrain`, `huggingface-hub`. Dev: `pytest`.

Silero VAD loads via `torch.hub` (not a separate pip line).

---

## 3. Model setup

First `analyze` downloads and caches:

| Model | Identifier | Typical cache |
|-------|------------|---------------|
| Silero VAD | `snakers4/silero-vad` | `~/.cache/torch/hub/` |
| Cohere Transcribe 2 Nano | `CohereLabs/cohere-transcribe-2.0-nano` | Hugging Face cache |
| Cohere Transcribe 2 (optional) | `CohereLabs/cohere-transcribe-2.0` | Hugging Face cache |
| SpeechBrain ECAPA | `speechbrain/spkrec-ecapa-voxceleb` | SpeechBrain / HF cache |

After caches are warm, analysis uses **local weights only**.

---

## 4. CLI reference

Entry point: `classroom-analytics` → `classroom_analytics.cli:app`

### 4.1 `version`

```bash
classroom-analytics version
```

### 4.2 `analyze`

```bash
classroom-analytics analyze <AUDIO.wav> [OPTIONS]
```

| Argument / option | Default | Meaning |
|-------------------|---------|---------|
| `AUDIO` | (required) | Mono 16 kHz WAV path |
| `-o` / `--out-dir` | `outputs` | Output directory |
| `--asr-model` | `nano` | `nano` or `full` |
| `--device` | `cpu` | Only `cpu` allowed |
| `--recording-id` | WAV stem | Output folder id |
| `--language` | `en` | ASR language or `auto` |
| `--force-resample` | off | Downmix/resample to mono 16 kHz |
| `--asr-mode` | `full_file` | `full_file` \| `per_segment` \| `auto` |
| `--vad-pad-s` | `0.15` | Pad around VAD for per-segment ASR |
| `--speaker-count` | `auto` | `auto` \| `fixed2` \| `oracle` |
| `--oracle-k` | — | Required when `oracle` |
| `--skip-asr` | off | VAD + clustering debug path |
| `--teacher-rule` | `T1+T2` | `T1` \| `T2` \| `T1+T2` |
| `--labels-dir` | — | Optional labels for ablation table |
| `--cpu-threads` | runtime default | Thread cap override |
| `--preload-models` / `--no-preload-models` | preload on | ECAPA + ASR load/warmup |

### 4.3 `eval`

```bash
classroom-analytics eval <RESULT_JSON> --labels-dir <DIR> [-o OUT] [--collar 0.25]
```

---

## 5. Common workflows

### Default English class

```bash
classroom-analytics analyze data/raw/lesson.wav -o outputs --asr-model nano --language en --device cpu
```

### Resample non-conforming WAV

```bash
classroom-analytics analyze data/raw/lesson.wav -o outputs --force-resample
```

### Ablations

```bash
classroom-analytics analyze data/raw/lesson.wav -o outputs --speaker-count fixed2
classroom-analytics analyze data/raw/lesson.wav -o outputs --teacher-rule T1 --labels-dir labels
```

### Evaluate a run

```bash
classroom-analytics eval outputs/yt_rec_b/result.json --labels-dir labels -o results/yt_rec_b
```

### Tests

```bash
pytest -q
# Verified suite: 134 passed
```

---

## 6. Input requirements

- **Format:** WAV  
- **Channels:** mono (or `--force-resample`)  
- **Sample rate:** 16_000 Hz (or `--force-resample`)  
- **Privacy:** Keep recordings on the laptop; never commit `*.wav`

---

## 7. Output directory layout

`outputs/<recording_id>/`:

| File | Description |
|------|-------------|
| `vad_segments.json` | Speech intervals |
| `transcript.jsonl` | Words with timestamps + language |
| `speakers.json` / `timeline.json` | Clustering + `SPK_xx` segments |
| `roles.json` | Teacher / student map |
| `result.json` | Structured analytics JSON |
| `report.md` / `report.html` | One-page report (no embedded audio) |
| `p*_summary.json` | Stage timings / helpers |

---

## 8. Troubleshooting

| Symptom | Likely cause | Action |
|---------|--------------|--------|
| `AudioValidationError` | Wrong rate/channels | Use `--force-resample` or convert offline |
| GPU / CUDA errors | Wrong torch build | Install `+cpu` wheels |
| Slow first run | Model download | Wait for cache; then offline |
| OOM / high RSS | Nano + ECAPA on long audio | Close other apps; 16 GB preferred |
| Empty student talk | Quiet far-field / VAD miss | Speech recovery helps audible cases; inaudible speech remains hard |
| `--device cuda` rejected | Product rule | Use `--device cpu` |
| Language redacted to `<unsupported>` | Unsupported script | Set `--language` correctly or `auto` |

---

## 9. Development notes

- Editable install: `pip install -e ".[dev]"`  
- Tests live under `tests/`; `pythonpath = ["src"]` in `pyproject.toml`  
- JSON output schema is provisional — keep field names stable unless intentionally versioned
