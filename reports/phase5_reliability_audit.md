# Phase 5 — End-to-end reliability and final readiness audit

**Date:** 2026-12-09  
**Constraint:** CPU-only; default ASR mode unchanged (`full_file`); no fabricated classroom accuracy.  
**Tests:** **84 passed** (`pytest -q`)  
**Privacy:** `python scripts/check_privacy.py` → `OK: no audio tracked by git.`  
**Raw timing:** `reports/phase5_reliability_raw.json`

---

## Code changes made (targeted only)

| Change | File(s) | Why |
|--------|---------|-----|
| Empty timeline no longer crashes analyze | `pipeline/teacher.py` | Verified: `identify_teacher([])` raised → exit 1 |
| Preserve `UNKNOWN` as role `unknown` in JSON | `pipeline/p4.py` `_word_json` | Verified: coerced to `student` |
| Exclude `language_mismatch` from question text scoring | `pipeline/questions.py` | Verified: mismatch tokens could drive false questions |
| Record E2E `pipeline_realtime_factor` / wall / stage timings | `pipeline/p4.py`, `cli.py` | Verified: only P1 RTF was stored |
| Reliability unit/integration tests | `tests/test_reliability_e2e.py` | Phase 5 requirement |
| Docs | `README.md`, `FAILURES.md` | Phase 5 requirement |

**Not changed:** default `--asr-mode`, clustering, teacher scoring rules, Whisper/cloud/diarization stack.

---

## 1. Full pipeline verification

Trace (happy path):

```text
WAV → audio.load_wav
    → vad.run_vad (Silero)
    → asr.transcribe_waveform (Cohere Nano, full_file default)
    → p2: windows → ECAPA embed → average-linkage cluster → timeline
    → p3: identify_teacher (T1/T2)
    → p4: assign_words → detect_questions → compute_metrics → result.json
    → p5: report.md + report.html from same result dict
```

| Stage | Connection | Status |
|-------|------------|--------|
| Audio → VAD | In-memory waveform | OK |
| VAD → ASR | Full waveform (default); VAD used for gated only | OK |
| ASR → P3/P4 words | In-memory `Word` list | OK |
| VAD → P2 windows | In-memory segments | OK |
| P2 → P3 segments | In-memory | OK |
| P3 roles → P4 assign | `role_map` + teacher id | OK |
| P4 → P5 | Same `p4.result` object | OK (metrics agree) |

### Issues found

| Issue | Severity | Disposition |
|-------|----------|-------------|
| Empty/silent → crash at teacher ID | High | **Fixed** |
| UNKNOWN role → student in JSON | Medium | **Fixed** |
| `language_mismatch` in questions | Medium | **Fixed** (excluded like unsupported for scoring/display) |
| Timeline silence ≠ VAD `silence_pct` | Medium | **Documented** (not redesigned) |
| `meta.realtime_factor` was P1-only | Medium | **Fixed** (added pipeline fields; keep P1 field) |
| ASR dominates RTF ≫ 1 | Known | Documented; no false RTF&lt;1 claim |

---

## 2. Output consistency

Measured on `opensource_2spk_30s.wav` full `analyze` (exit 0):

| Check | Result |
|-------|--------|
| Speakers in `result.json` | 2 |
| Words | 82 |
| Questions | 2 |
| UNKNOWN words | 1 with role **`unknown`** (preserved) |
| Timestamps ≤ duration | **true** |
| Report mentions teacher | **true** |
| MD/HTML from same `result` | Yes (by construction + unit test) |

Remaining inconsistency (by design today): timeline silence rows fill gaps between speaker segments; `metrics.silence_pct` uses VAD speech budget. Values can disagree slightly.

---

## 3. Reliability tests

Added `tests/test_reliability_e2e.py` covering:

- Empty/silent WAV load; empty timeline teacher; silent P3→P5 write  
- Single / two / three speaker role maps  
- Very short speech + long silence timeline  
- Overlapping boundary assignment  
- Empty ASR word list  
- UNKNOWN preservation in JSON  
- Mixed-language mismatch excluded from questions  
- Invalid sample rate; corrupt file  
- JSON ↔ report agreement + timestamp bounds  

**Suite result:** `84 passed` (entire `tests/`).

No claimed real-classroom accuracy.

---

## 4. Performance and resources

Fixture: `opensource_2spk_30s.wav` (30.0s), Nano, `language=en`, `speaker-count=fixed2`, CPU.

| Metric | Value |
|--------|-------|
| Total wall-clock | **102.2 s** |
| Full-pipeline RTF | **3.41** |
| `meta.pipeline_realtime_factor` | **3.29** (through P4) |
| P1 RTF (`meta.realtime_factor`) | **2.95** |
| ASR runtime | **87.9 s** |
| VAD runtime | **0.71 s** |
| Embed + cluster (P2) | **10.1 s** (embed 10.07; cluster 0.03) |
| CUDA | **false** / device cpu |

**Do not claim RTF &lt; 1** — not measured on this host for any full pipeline run.

Parent-process peak RSS helper returned 0 on this Windows host; prior analyze WorkingSet observations were ~1.0–1.1 GB class for Nano CLI.

---

## 5. Offline and privacy audit

| Check | Result |
|-------|--------|
| Cloud transcription during analyze | **No** (local Cohere weights) |
| Audio in git | **None** (`check_privacy.py` OK) |
| Model download vs offline | Documented in README (cache then offline) |
| Temp audio cleanup | Pipeline does not write temp WAVs; caches persist in HF/torch hub (expected) |
| Logs / CLI | Counts and RTF; full transcript only in gitignored artifacts |
| Reports | No `<audio>` embed (`test_report.py`) |

First-run still needs network for cache miss (Silero hub, HF, SpeechBrain).

---

## 6. Documentation

- `README.md` — install, cache, CPU, languages, CLI, outputs, limits, RTF honesty  
- `FAILURES.md` — ≥3 reproducible cases (overlap, ASR loop, wrong language, silent crash path)

---

## 7. Readiness verdict

| Criterion | Status |
|-----------|--------|
| E2E path connected | **Yes** |
| Defaults intact (`full_file`) | **Yes** |
| Critical silent-audio crash | **Fixed** |
| UNKNOWN preserved | **Fixed** |
| Tests green | **84 passed** |
| Privacy check | **Pass** |
| RTF &lt; 1 hand-in target | **Not met** on this CPU |
| Classroom accuracy claim | **None** (needs labeled mentor WAVs) |

**Ready for:** continued local development, labeled eval when audio is authorized.  
**Not ready to claim:** realtime classroom processing on this laptop without further optimization / hardware.

---

## Recommended next steps (no code in this phase)

1. Mentor-approved classroom WAVs + labels → DER / talk-time / question F1.  
2. Optional: unify timeline silence with VAD (design change).  
3. Optional: further ASR speed work (still experimental gated; do not flip default without quality gates).
