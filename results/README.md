# Evaluation results (no audio)

Per-recording tables from:

```bash
classroom-analytics eval path/to/result.json --labels-dir labels --out-dir results
```

or:

```bash
python scripts/evaluate.py path/to/result.json --labels-dir labels --out-dir results
```

Files: `<recording_id>_eval.json`, `<recording_id>_eval.md`.

Smoke fixture (no audio):

```bash
classroom-analytics eval schemas/example_class_result.json --labels-dir labels --out-dir results
```
