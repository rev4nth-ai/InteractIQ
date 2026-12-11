# Phase 11 — Comparison to Frozen Phase 10

Phase 7–10 reports and outputs are **immutable baselines**.

## Accuracy (auto, labelled 0–600 s)

| Rec | P10 DER | P11 DER | P10 T\|err\| | P11 T\|err\| | P10 stud talk | P11 stud talk | P10 K | P11 K |
|-----|--------:|--------:|-------------:|-------------:|--------------:|--------------:|------:|------:|
| A | 0.146 | 0.146 | 65.0 s | 62.0 s | 0 | 0 | 1 | 1 |
| B | 0.271 | 0.287 | 83.1 s | 81.0 s | ~0 | **24.4 s** | 2 | 2 |
| C | 0.301 | 0.300 | 44.7 s | **35.8 s** | ~23 | ~22 | 2 | 2 |

## Questions

| Rec | P10 Q-T F1 | P11 Q-T F1 | P10 Q-S F1 | P11 Q-S F1 |
|-----|-----------:|-----------:|-----------:|-----------:|
| A | 0.50 | 0.33 | — | — |
| B | 0.65 | **0.81** | 0 | 0 |
| C | 0.20 | **0.33** | 0.67 | 0.67 |

## Speed (illustrative microbench — not sustained proof)

| Profile | P10 | P11 |
|---------|----:|----:|
| Warm ASR 30s RTF | ~1.6+ | **1.21** |
| Warm P1+P2 30s RTF | 2.56 | 2.55 |
| Sustained 600s RTF&lt;1 | no | no |

Full narrative: [`phase11_final_report.md`](phase11_final_report.md).
