# Hand-in checklist (BEA-473)

Use this before submitting the private repository.

## Required deliverables

- [ ] Private repository (not public)
- [ ] One-command pipeline: `classroom-analytics analyze <mono_16kHz.wav> -o outputs`
- [ ] `result.json` + `report.md` / `report.html` for **≥ 3** English-medium class recordings (10–40 min)
- [ ] Evaluation script: `classroom-analytics eval` / `scripts/evaluate.py`
- [ ] Ground-truth labels in `labels/` (**no audio**) — ≥10 minutes labelled per recording
- [ ] Results tables in `results/`
- [ ] ≥ 1 ablation (A1: `--speaker-count auto` vs `fixed2`; A2 optional via `--teacher-rule`)
- [ ] Three failure cases: `FAILURES.md`
- [ ] Design doc: `DESIGN.md` (written before coding; changelog updated)
- [ ] README with fresh-laptop setup + **CPU and RAM used**

## Privacy gate

- [ ] No `*.wav` / classroom audio in git history or remote
- [ ] `.gitignore` blocks audio + model caches + `outputs/`
- [ ] Raw audio deleted from laptop when the task ends (`data/raw/` cleared)
- [ ] Only anonymous labels (`T`, `S1`, …)

```powershell
# Quick local check (PowerShell)
Get-ChildItem -Recurse -Include *.wav,*.mp3,*.m4a -File -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -notmatch '\\.venv\\' }
# Expect: nothing under the repo (or only outside gitignored data/raw while working)
```

## Performance gate

- [ ] Default ASR: Transcribe 2 **Nano** on CPU
- [ ] Documented RTF for a ~40 min class: **RTF &lt; 1** (wall clock &lt; duration)
- [ ] Peak RAM noted in README (Nano ~3.5–4 GB class; leave headroom on 8–16 GB laptops)
- [ ] Thread caps applied (`classroom_analytics.runtime.configure_cpu_threads`)

## Mentor schema

- [ ] Confirm / replace provisional JSON (`schemas/result.provisional.json`) with mentor shared format
- [ ] Re-run analyze + eval after schema adapter if needed

## Ablation commands (record both)

```bash
classroom-analytics analyze data/raw/class_001.wav -o outputs --speaker-count auto
classroom-analytics analyze data/raw/class_001.wav -o outputs/class_001_fixed2 --speaker-count fixed2
classroom-analytics eval outputs/class_001/result.json --labels-dir labels -o results
classroom-analytics eval outputs/class_001_fixed2/class_001/result.json --labels-dir labels -o results
```
