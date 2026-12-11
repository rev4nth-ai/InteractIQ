# Ground-truth labels (no audio)

Hand labels for evaluation (BEA-473). **Do not commit classroom audio** — only these anonymous label files.

## Per recording

| File | Purpose |
|------|---------|
| `<recording_id>.meta.json` | Labelled time range + annotator notes |
| `<recording_id>.turns.jsonl` | Speaker turns: `T`, `S1`, `S2`, … or `silence` |
| `<recording_id>.questions.jsonl` | Questions with asker label + optional text |

Label **at least 10 minutes** of each recording (`labelled_range` in meta).

See `example_class.*` for the format. Copy and rename for real recordings (`class_001`, …).

### Phase 7 YouTube targets (templates only)

| ID | Status |
|----|--------|
| `yt_rec_a.*` | Placeholder — **not** ground truth until annotated after local WAV |
| `yt_rec_b.*` | Placeholder — **not** ground truth |
| `yt_rec_c.*` | Placeholder — **not** ground truth |

Provenance: [`docs/DATASET_PROVENANCE.md`](../docs/DATASET_PROVENANCE.md).  
Do not run eval against placeholder silence spans.

**Full annotation rules (speaker IDs, timestamps, roles, questions, validation):**  
[`docs/ANNOTATION_GUIDE.md`](../docs/ANNOTATION_GUIDE.md)
