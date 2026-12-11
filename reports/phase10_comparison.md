# Phase 10 — Comparison to Immutable Phase 7 / 8 / 9 Baselines

Baselines untouched: `reports/phase7_*`, `reports/phase8_*`, `reports/phase9_*`.

## Accuracy (auto mode, 600 s clips)

| Rec | P7 DER | P10 DER | P7 T\|err\| | P10 T\|err\| | P7 Q-T F1 | P10 Q-T F1 |
|-----|-------:|--------:|-----------:|------------:|----------:|-----------:|
| A | 0.260 | **0.146** | 134.8 s | **65.0 s** | 0.273 | **0.500** |
| B | 0.326 | **0.271** | 111.2 s | **83.1 s** | 0.643 | **0.654** |
| C | 0.354 | **0.301** | 124.5 s | **44.7 s** | 0.074 | **0.200** |

## Speed (illustrative)

| Profile | Pipeline RTF |
|---------|-------------:|
| P8 30 s full_file | 4.94 |
| P9 warm 30 s full_file | 4.17 |
| P10 warm P1+P2 30 s | **2.56** |
| P7 A 600 s | 4.73 |
| P10 A 600 s | **7.95** (worse sustained) |

Warm microbench improved; long-run RTF did not hit &lt;1 and A/B sustained runs were slower than P7.
