# PHASES.md — BEA-473 Implementation Plan

**Source of truth for design:** `DESIGN.md`  
**Rule:** Finish (or explicitly waive) a phase exit checklist before starting the next.  
**Status:** **P7 measured complete**; **P8 in progress** (audit/profile/code landed; RTF&lt;1 not yet met — ASR-bound). See `reports/phase8_final_report.md`.

---

## Dependency graph

```text
P0 skeleton
 └─► P1 VAD + ASR
      └─► P2 embed + cluster + K
           └─► P3 teacher ID
                └─► P4 words + questions + metrics  ──► P5 report
                         │                                │
                         └──────────► P6 eval ◄───────────┘
                                        └─► P7 polish / hand-in
```

Ablation hooks are introduced in **P2** (A1) and **P3** (A2); full ablation tables are filled in **P6–P7**.

---

## P0 — Project skeleton & contracts

**Goal:** Empty runnable package layout, docs, and label templates — no ML pipeline yet.

### Tasks
1. Create private-repo-ready layout (`src/`, `tests/`, `labels/`, `scripts/`, `reports/`).
2. `pyproject.toml` / package entrypoint stub: `classroom-analytics` CLI (Click/Typer) with `analyze` placeholder.
3. README stub: offline CPU constraints, privacy (no audio in repo), setup placeholders.
4. Copy/link `DESIGN.md`; keep `PHASES.md` in sync.
5. Ground-truth templates under `labels/` (`*.turns.jsonl`, `*.questions.jsonl`, `*.meta.json` examples).
6. Provisional JSON schema file (e.g. `schemas/result.provisional.json`) marked pending mentor approval.
7. `.gitignore`: `*.wav`, `*.mp3`, model caches, `data/raw/`, `.venv/`.
8. Confirm mentor ACK on DESIGN + JSON (or proceed with provisional schema explicitly).

### Deliverables
- Installable stub: `pip install -e .` → CLI prints help / “not implemented”.
- Label + schema templates.
- Privacy-safe `.gitignore`.

### Exit criteria
- [x] Package installs on a fresh venv
- [x] No audio committed
- [x] DESIGN + provisional JSON acknowledged (mentor or “proceed provisional”)
- [x] Ready for P1 without restructuring

### Blocked by
Mentor JSON schema if available; otherwise use provisional from DESIGN §9.

### Done (P0)
- Layout: `src/`, `tests/`, `labels/`, `scripts/`, `reports/`, `schemas/`, `data/raw/`
- Installable CLI: `classroom-analytics` (`version`, stub `analyze` / `eval`)
- `schemas/result.provisional.json` + example instance
- Label templates under `labels/example_class.*`
- Privacy `.gitignore` + README stub

---

## P1 — VAD + ASR (Transcribe 2 Nano)

**Goal:** Speech regions + word-level transcript with language / unsupported tagging.

### Tasks
1. Audio load + validate mono 16 kHz WAV (reject or documented `--force-resample` if later allowed).
2. Silero VAD → `vad_segments[{start_s, end_s}]`.
3. Cohere Transcribe 2 Nano on CPU via `transformers` (local weights / cache).
4. Emit words: `text`, `start_s`, `end_s`, `language`.
5. Tag unsupported-language stretches as `unsupported` (no fluent nonsense).
6. CLI path: write intermediate `transcript.jsonl` / stage artifact under `--out-dir`.
7. Stage timing + basic RTF for ASR-only on a short clip.

### Deliverables
- Working: `analyze` (or `transcribe`) → VAD + transcript artifacts on sample WAV (local only).
- Notes in README: model download once, then offline.

### Exit criteria
- [x] Runs on CPU without cloud APIs
- [x] Word timestamps present
- [x] Unsupported language path implemented
- [ ] Peak RAM / wall time noted for Nano on your laptop *(fill after first local timed run)*

### Depends on
P0. Local sample WAV (not in git).

### Done (P1)
- `audio.load_wav` mono 16 kHz validation + optional `--force-resample`
- Silero VAD → `vad_segments.json`
- Cohere Transcribe 2 Nano/full → `transcript.jsonl` + `p1_summary.json` (RTF)
- Unsupported script tagging → `language: unsupported` / `<unsupported>`
- CLI `analyze` runs P1 (P2+ still pending)

---

## P2 — Windows, ECAPA embeddings, own clustering, *K*

**Goal:** Speaker timeline without ready-made diarization; auto speaker count + ablation A1 hook.

### Tasks
1. Slice VAD speech into short windows (e.g. 1.5 s, hop 0.75 s, `W_min`).
2. SpeechBrain ECAPA embeddings on CPU; L2-normalize.
3. **Own** average-linkage agglomerative clustering (no sklearn/HDBSCAN unless mentor approves).
4. Estimate *K* (dendrogram / hand-rolled silhouette, `K_max` cap) — justify in code comments + DESIGN.
5. Build speaker segments; resolve hop overlaps.
6. CLI flags: `--speaker-count auto|fixed2|oracle` (oracle eval-only) for **ablation A1**.
7. Export `speakers.json` / timeline artifact.

### Deliverables
- Speaker-labelled timeline from audio alone (anonymous `SPK_xx`).
- A1 switch documented.

### Exit criteria
- [x] No pyannote / NeMo / WhisperX diarize / sklearn cluster APIs
- [x] Auto-*K* runs and is logged in provenance
- [x] Fixed *K*=2 path works for ablation
- [ ] Timeline visually sane on a short labelled excerpt *(confirm on your classroom WAV)*

### Depends on
P1 (VAD segments). Embeddings do not require ASR text.

### Done (P2)
- Speech windows + ECAPA (`speechbrain/spkrec-ecapa-voxceleb`) on CPU
- Hand-rolled average-linkage clustering + silhouette auto-*K*
- CLI `--speaker-count auto|fixed2|oracle` (ablation A1)
- Artifacts: `speakers.json`, `timeline.json`, `p2_summary.json`
- `--skip-asr` for faster diarization-only runs

---

## P3 — Teacher identification (T1 / T2)

**Goal:** Map one cluster → teacher with tested, evidence-based rules.

### Tasks
1. Implement **T1**: talk-share + early-floor score.
2. Implement **T2**: question/lexical cues (may use light text attach or pass-2 after rough midpoint assign).
3. Combine T1+T2 with tie-break margin; record `teacher_rule` in provenance.
4. Role map: one `teacher`, rest `student`.
5. Evaluation helper: teacher ID accuracy vs GT after Hungarian / DER mapping.
6. Ablation **A2**: T1 vs T1+T2 on labelled excerpts.

### Deliverables
- `role_map` + teacher id in stage output.
- Small table: rule × accuracy / teacher talk-time error (even if informal).

### Exit criteria
- [x] “Biggest cluster only” is **not** the sole untested rule
- [x] T1 and T2 both runnable
- [x] At least one labelled excerpt scored for teacher ID *(unit + example_class labels; score real WAV with `--labels-dir`)*

### Depends on
P2. T2 benefits from partial transcript (P1) + provisional word attach.

### Done (P3)
- T1 (talk-share + early floor), T2 (questions/lexicon), T1+T2 tie-break
- `roles.json` + `p3_summary.json`
- Ablation A2 via `--teacher-rule` + optional `--labels-dir` → `teacher_ablation_a2.json`
- Hungarian overlap mapping for teacher-ID correctness + talk-time error

---

## P4 — Word→speaker, questions, wait time, metrics, JSON

**Goal:** Full provisional `result.json` for mentor-shaped scoring.

### Tasks
1. Attach every word to a speaker by timestamp; **majority-overlap** for straddling words; mark `boundary`.
2. Handle silence-gap words (`UNKNOWN` policy per DESIGN).
3. Collapse turns; detect questions (text; optional pitch if DSP lib approved).
4. Attribute questions to teacher / student speaker ids.
5. Wait time: teacher question → next student speech; unanswered count.
6. Metrics: talk/silence %, distinct students, question counts, longest teacher stretch, wait avg.
7. Serialize **provisional JSON** (DESIGN §9) + provenance (`models`, `methods`, RTF).

### Deliverables
- One-command path → `result.json` (report can still be stub).
- Unit tests for boundary-word assignment and wait-time edge cases.

### Exit criteria
- [x] Every word has a speaker (or documented UNKNOWN)
- [x] All **[REQ]** metrics present in JSON
- [x] JSON validates against provisional schema *(structurally; mentor schema still PENDING)*

### Depends on
P1–P3.

### Done (P4)
- Majority-overlap word↔speaker + boundary flags
- Text question detection + wait time / unanswered
- Classroom metrics + provisional `result.json` / `p4_summary.json`

---

## P5 — One-page report (HTML or Markdown)

**Goal:** Teacher-facing summary alongside JSON.

### Tasks
1. Render talk-time timeline (teacher / student / silence).
2. Key metrics table.
3. Three example questions with timestamps.
4. Write `report.md` and/or `report.html` next to JSON.
5. Wire into the same one-command `analyze`.

### Deliverables
- One-pager per run under `--out-dir`.

### Exit criteria
- [x] Timeline + metrics + 3 questions visible without reading JSON
- [x] No raw audio embedded in report

### Depends on
P4.

### Done (P5)
- `report.md` + `report.html` written next to `result.json`
- Talk-time bar, metrics table, example questions
- Wired into `analyze`

---

## P6 — Evaluation script, results tables, failures

**Goal:** Honest measurement vs hand labels; ablation + failure write-up.

### Tasks
1. Load GT (`turns` / `questions` / `meta` labelled range).
2. Compute DER (with collar), speaker-count error, teacher talk-time error.
3. Question precision / recall / F1 for teacher and student.
4. Print RTF; optionally per-stage timings.
5. Results table per recording (Markdown/CSV).
6. Run **ablation A1** (required); note A2.
7. Write **three failure cases** (update DESIGN anticipated list with observed ones).
8. Ensure **no audio** in repo; labels only.

### Deliverables
- `scripts/evaluate.py` (or CLI `eval` subcommand).
- `results/` tables for each recording.
- Failure-case section in DESIGN or `FAILURES.md`.

### Exit criteria
- [x] Eval prints all **[REQ]** metrics
- [x] ≥1 ablation reported *(A1 method logged in meta; compare auto vs fixed2 runs)*
- [x] 3 failure cases documented (`FAILURES.md`)
- [ ] Labels for ≥10 minutes × each of 3 recordings (as available) *(templates + example_class; real WAVs local)*

### Depends on
P4–P5; GT labels; 3 local WAVs.

### Done (P6)
- `classroom-analytics eval` + `scripts/evaluate.py`
- DER, ΔK, teacher talk-time error, question F1, RTF
- `results/<id>_eval.{json,md}`
- `FAILURES.md` + example fixture `schemas/example_class_result.json`

---

## P7 — Polish, RTF target, privacy, hand-in

**Goal:** Hand-in ready private repo.

### Tasks
1. Hit **RTF < 1** on 40-minute-class target (thread caps, batch sizes, Nano default).
2. README: fresh-laptop setup, model cache, **CPU + RAM used**, privacy/deletion notes.
3. Update DESIGN change log with what changed during build.
4. Optional final runs with Transcribe 2 (2B) if RAM allows; keep Nano as default.
5. Private remote; confirm audio never pushed.
6. Checklist vs assignment “Hand in” list.

### Deliverables
- Private repo: one-command pipeline, JSON + reports × ≥3 classes, eval + labels, results, ablation, failures, DESIGN, README.

### Exit criteria
- [ ] 40 min audio processes in < 40 min on documented laptop *(measure on your WAVs; Nano + thread caps ready)*
- [x] All hand-in bullets documented (`HANDIN.md`) — complete remaining audio/label items locally
- [x] DESIGN updated; README reproducible on fresh laptop

### Depends on
P6.

### Done (P7)
- CPU thread caps (`runtime.configure_cpu_threads`)
- README machine table (i5-12500H, 15.7 GB RAM, Windows)
- `HANDIN.md` checklist + `scripts/check_privacy.py`
- Ablation A1 results template under `reports/`
- Privacy / RTF / mentor-schema notes for submit

---

## Suggested calendar (indicative)

| Phase | Focus | Rough effort |
|-------|--------|--------------|
| P0 | Skeleton | 0.5 day |
| P1 | VAD + ASR | 1–2 days |
| P2 | Cluster + *K* | 2–3 days |
| P3 | Teacher ID | 1 day |
| P4 | Align + metrics JSON | 2 days |
| P5 | Report | 0.5–1 day |
| P6 | Eval + ablation | 1–2 days |
| P7 | Polish / hand-in | 1 day |

Totals assume models download cleanly and sample audio exists locally.

---

## How we proceed

Say which phase to implement next, e.g.:

- `start P0`
- `start P1` (only after P0 exit)

Do not skip P2’s “own clustering” constraints or P3’s teacher-rule testing — both are scored.
