# Dataset provenance (Phase 7 — YouTube / OCW discovery)

This page covers recordings A, B, and C. The twelve classes added on 29 December 2026 are listed in [YOUTUBE_CLASSROOM_EVALUATION.md](YOUTUBE_CLASSROOM_EVALUATION.md).

**Rule:** InteractIQ never commits classroom or lecture audio. WAV files stay under gitignored `data/raw/`.

## How to obtain audio legally

1. Prefer sources with an explicit open license (MIT OCW **CC BY-NC-SA**, Open Yale Courses **CC BY-NC-SA 3.0**).
2. Download from the **publisher’s own site** when possible (ocw.mit.edu, oyc.yale.edu) or via their documented YouTube channel, respecting YouTube ToS and license terms.
3. Do **not** use InteractIQ scripts to scrape or bypass access controls.
4. Run `scripts/prepare_audio.py` on the local file only.

## Selected recordings (targets)

| ID | Role | Source (YouTube) | License (stated) | Local WAV | Labels | Analyze/Eval |
|----|------|------------------|------------------|-----------|--------|--------------|
| `yt_rec_a` | Teacher-led | [6.006 Lec 1](https://www.youtube.com/watch?v=HtSuA80QTyo) | CC BY-NC-SA (MIT OCW) | **ready** `data/raw/yt_rec_a.wav` (0–40 min) | **pending** | **awaiting labels** |
| `yt_rec_b` | Interactive Q&A | [6.003 Signals Lec 1](https://www.youtube.com/watch?v=-FHm2pQmiSM) | CC BY-NC-SA (MIT OCW) | **ready** `data/raw/yt_rec_b.wav` (0–40 min; Archive mirror) | **pending** | **awaiting labels** |
| `yt_rec_c` | Multi-speaker discussion | [Society of Mind Q&A 1](https://www.youtube.com/watch?v=LuJFPVY1Nzo) | CC BY-NC-SA (MIT OCW) | **ready** `data/raw/yt_rec_c.wav` (0–40 min; Archive mirror) | **pending** | **awaiting labels** |

### Obtain notes (2026-12-10)

- **A:** YouTube via `yt-dlp` (`player_client=android`) → mono 16 kHz clip.
- **B/C:** YouTube blocked (403 / SABR); obtained from Internet Archive MIT OCW mirrors (`MIT6.003F11` lec01, `MIT6.868JF11` lec04), same CC BY-NC-SA terms, then `prepare_audio.py`.
- Staging media under `data/raw/_staging/` is gitignored; do not commit.

Full candidate table: `reports/phase7_youtube_candidates.md`.  
Selection rationale: `reports/phase7_dataset_selection.md`.

## Provenance sidecar

Each prepared WAV should have `data/raw/<id>.provenance.json` written by `prepare_audio.py` with URL, title, channel, license, clip window, and validation stats.

## License caution (CC BY-NC-SA)

Non-commercial educational coursework use is typically compatible with **NC**, but you must:

- Keep attribution (course, instructor, MIT/Yale OCW).
- Not redistribute audio commercially.
- Follow any additional YouTube / institutional terms.

This project stores **labels only** in git; audio stays local.

## Privacy

Prefer adult university lecture halls. Avoid K–12 videos featuring identifiable minors unless separate permission exists.
