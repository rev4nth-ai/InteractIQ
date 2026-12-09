# Ablation A1 — speaker-count method

Fill after two analyze runs on the same recording (no audio in this file).

| Recording | Method | K | DER | ΔK | Teacher talk \|err\| (s) | Q F1 (T) | Q F1 (S) | RTF |
|-----------|--------|---|-----|----|--------------------------|----------|----------|-----|
| class_001 | auto (`agglomerative_silhouette`) |  |  |  |  |  |  |  |
| class_001 | fixed2 | 2 |  |  |  |  |  |  |
| class_002 | auto |  |  |  |  |  |  |  |
| class_002 | fixed2 | 2 |  |  |  |  |  |  |
| class_003 | auto |  |  |  |  |  |  |  |
| class_003 | fixed2 | 2 |  |  |  |  |  |  |

Commands:

```bash
classroom-analytics analyze data/raw/class_001.wav -o outputs/a1_auto --speaker-count auto
classroom-analytics analyze data/raw/class_001.wav -o outputs/a1_fixed2 --speaker-count fixed2
classroom-analytics eval outputs/a1_auto/class_001/result.json -o results
classroom-analytics eval outputs/a1_fixed2/class_001/result.json -o results
```
