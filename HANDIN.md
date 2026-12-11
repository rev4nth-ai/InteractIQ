# Hand-in checklist (BEA-473)

Use this before submitting the private repository.

## Phase completion snapshot (2026-12-10)

| Phase | Status |
|-------|--------|
| P0–P5 pipeline + Phase 5 reliability | Done in-repo |
| Phase 6 eval tooling / synthetic checks | Done (real classroom scores still pending) |
| **Phase 7 YouTube discovery + prep + measured eval** | **Measured complete** — 10 min ×3 analyze/eval/A1 (see `reports/phase7_results.json`) |
| Hand-in RTF &lt; 1 on 40‑min class | **Not met** on current laptop (see perf reports) |

See `reports/phase7_evaluation_summary.md` for the Phase 7 board.

## Required deliverables

- [ ] Private repository (not public)
- [x] One-command pipeline: `classroom-analytics analyze <mono_16kHz.wav> -o outputs`
- [x] `result.json` + `report.md` / `report.html` for **≥ 3** English-medium class recordings (10 min clips) — `outputs/yt_rec_a` + `outputs/phase7/*`
- [x] Evaluation script: `classroom-analytics eval` / `scripts/evaluate.py`
- [x] Ground-truth labels in `labels/` (**no audio**) — ≥10 minutes labelled per recording — OCW-SRT transcript labels for `yt_rec_a/b/c`
- [x] Results tables in `results/` — `results/phase7_*` + `reports/phase7_results.json`
- [x] ≥ 1 ablation (A1: `--speaker-count auto` vs `fixed2`) — measured for A/B/C
- [x] Three failure cases: `FAILURES.md`
- [x] Design doc: `DESIGN.md` (written before coding; changelog updated)
- [x] README with fresh-laptop setup + **CPU and RAM used**
- [x] Phase 7 discovery docs: `reports/phase7_youtube_candidates.md`, `phase7_dataset_selection.md`, `docs/DATASET_PROVENANCE.md`, `scripts/prepare_audio.py`

## Privacy gate

- [ ] No `*.wav` / classroom audio in git history or remote
- [ ] `.gitignore` blocks audio + model caches + `outputs/`
- [ ] Raw audio deleted from laptop when the task ends (`data/raw/` cleared)
- [ ] Only anonymous labels (`T`, `S1`, â€¦)

```powershell
# Quick local check (PowerShell)
Get-ChildItem -Recurse -Include *.wav,*.mp3,*.m4a -File -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -notmatch '\\.venv\\' }
# Expect: nothing under the repo (or only outside gitignored data/raw while working)
```

## Performance gate

- [ ] Default ASR: Transcribe 2 **Nano** on CPU
- [ ] Documented RTF for a ~40 min class: **RTF &lt; 1** (wall clock &lt; duration)
- [ ] Peak RAM noted in README (Nano ~3.5â€“4 GB class; leave headroom on 8â€“16 GB laptops)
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

## Phase 6 â€” evaluation evidence (before final submission)

Follow `docs/ANNOTATION_GUIDE.md`. Read limitations in `reports/phase6_evaluation_readiness.md`.

### Required evidence (real mentor-approved recordings only)

- [ ] â‰¥ **3** English-medium classroom WAVs processed locally (audio **not** in git)
- [ ] For **each** recording: `labels/<id>.meta.json`, `.turns.jsonl`, `.questions.jsonl`
- [ ] Each `labelled_range` covers **â‰¥ 10 minutes**
- [ ] Labels pass schema validation (`load_recording_labels` / no `LabelValidationError`)
- [ ] `classroom-analytics eval â€¦` â†’ `results/<id>_eval.json` + `results/<id>_eval.md`
- [ ] Results table includes: **DER (DER-like)**, speaker-count error, teacher talk-time \|err\|, question F1 (teacher + student), RTF
- [ ] Ablation **A1** pair (auto vs fixed2) with both eval outputs retained under `results/`
- [ ] `FAILURES.md` lists **3** observed failure cases from real runs (not synthetic)
- [ ] Confirm DER numbers are interpreted as **project frame-based DER-like** (collar 0.25 s), not NIST md-eval

### Synthetic / tooling checks (already in repo â€” not classroom scores)

- [x] `docs/ANNOTATION_GUIDE.md`
- [x] `reports/phase6_evaluation_readiness.md`
- [x] `reports/phase6_synthetic_eval.json` (**synthetic only**)
- [x] `tests/test_eval_edge_cases.py` + `tests/test_labels_validation.py`

### Explicitly forbidden

- Fabricating classroom DER / F1 as if measured on real audio
- Committing unapproved student recordings or any `*.wav` classroom audio
- Changing default ASR mode / enabling cloud inference for hand-in runs

