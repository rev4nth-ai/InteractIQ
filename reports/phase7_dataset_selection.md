# Phase 7 — Dataset selection

**Date:** 2026-12-10  
**Source pool:** `reports/phase7_youtube_candidates.md`  
**Audio prepared locally 2026-12-10** (CC BY-NC-SA; gitignored under `data/raw/`).

## Selection targets

| Recording | Target profile | Selected candidate | Why |
|-----------|----------------|--------------------|-----|
| **A** `yt_rec_a` | Teacher-led lesson | **C1** [6.006 Lec 1 Peak Finding](https://www.youtube.com/watch?v=HtSuA80QTyo) | Clear MIT OCW English lecture (53:21), CC BY-NC-SA, single primary instructor; clip first **≤40 min** after legal obtain |
| **B** `yt_rec_b` | Interactive Q&A lecture | **C2** [6.003 Signals and Systems Lec 1](https://www.youtube.com/watch?v=-FHm2pQmiSM) | Verified student `AUDIENCE` turns + peer discussion in public transcript; ~48:40; CC BY-NC-SA |
| **C** `yt_rec_c` | Multi-speaker classroom discussion | **C4** [Society of Mind Q&A Session 1](https://www.youtube.com/watch?v=LuJFPVY1Nzo) | Explicit multi-student Q&A; CC BY-NC-SA; clip a contiguous **10–40 min** window after legal obtain |

### Alternates (if a primary cannot be obtained)

| Slot | Alternate | Note |
|------|-----------|------|
| A | C6 Superposition | Longer; interaction less verified |
| B | C3 Finance intro | Strong Q&A; multi-instructor complicates teacher ID |
| C | C5 Society of Mind Intro | Longer than C4; still multi-speaker |

## Duration note (honest gap)

Ideal native length 10–40 minutes is rare for full university lectures. Selected sources are **~49–106 minutes**. Plan:

1. Legally download full media from MIT OCW / YouTube under CC BY-NC-SA.
2. `prepare_audio.py --start-s … --end-s …` to export a **10–40 minute** mono 16 kHz WAV.
3. Annotate **≥10 minutes** inside that clip per `docs/ANNOTATION_GUIDE.md`.

## What is **not** selected

- C9–C12: too short, unclear license, or not continuous classroom audio.
- Any K–12 / minors-focused classroom upload.

## Status

| Step | Status |
|------|--------|
| Candidate discovery (≥10) | **Completed** |
| Three suitable sources chosen | **Completed** |
| Legal local audio on disk | **Completed** — `yt_rec_{a,b,c}.wav` mono 16 kHz, 2400 s each |
| Annotation ≥10 min × 3 | **Awaiting manual annotation** |
| Analyze / eval / A1 ablation | **Blocked on labels** (audio ready) |

Do **not** treat Phase 7 complete until labels + measured eval exist.
