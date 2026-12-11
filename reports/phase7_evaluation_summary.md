# Phase 7 — Evaluation summary (measured)

**Compiled:** 2026-12-10T11:55:23.024689+00:00
**Device:** CPU · **ASR:** full_file nano · **Clip:** 600 s each

> DER-like is the project's frame-based score (collar 0.25 s). **Not** NIST DER.

## Status board

| Work item | Status |
|-----------|--------|
| YouTube/OCW discovery + selection | Completed |
| Local mono 16 kHz WAVs | Completed |
| GT labels ≥10 min (OCW transcript-timed) | Completed |
| Analyze A/B/C auto + fixed2 | Completed |
| Eval + A1 ablation | Completed |

## Measured results

| Rec | Mode | RTF | Spk p/g | DER-like | T talk \|err\| (rel) | Q-T F1 | Q-S F1 |
|-----|------|-----|---------|----------|---------------------|--------|--------|
| yt_rec_a | auto | 4.734 | 2/1 | 0.260 | 134.8s (0.246) | 0.273 | 0.000 |
| yt_rec_a | fixed2 | 3.501 | 2/1 | 0.260 | 134.8s (0.246) | 0.273 | 0.000 |
| yt_rec_b | auto | 5.090 | 2/3 | 0.326 | 111.2s (0.272) | 0.643 | 0.000 |
| yt_rec_b | fixed2 | 4.641 | 2/3 | 0.326 | 111.2s (0.272) | 0.643 | 0.000 |
| yt_rec_c | auto | 3.887 | 3/2 | 0.354 | 124.5s (0.248) | 0.074 | 0.571 |
| yt_rec_c | fixed2 | 4.210 | 2/2 | 0.393 | 93.3s (0.186) | 0.067 | 0.800 |

## A1 ablation notes

Compare auto vs fixed2 rows per recording in the table above (same audio + labels).

Raw JSON: `D:/aiready9-11/reports/phase7_results.json`

