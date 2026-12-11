# InteractIQ / BEA-473 — Technical Audit Report

**Auditor role:** Senior Python ML engineer (read-only inspection)  
**Scope:** Existing P0–P7 codebase under `d:\aiready9-11`  
**Rules followed:** No source modifications, no dependency adds, no prohibited diarization libs. Features judged by code + prior observed runs, not by docs alone.  
**Status:** Findings only — **await approval before any fixes.**

---

## 1. Executive summary

The pipeline is **substantially implemented end-to-end** (CLI → VAD → ASR → ECAPA → custom cluster → teacher ID → word assign → questions → metrics → JSON/HTML → eval). Architecture matches the brief’s allowed stack.

It is **not hand-in complete** on evidence:

| Area | Verdict |
|------|---------|
| Functional skeleton | Strong |
| Spec compliance | Mixed (pitch missing; offline = “after cache”; mentor JSON pending) |
| Correctness edge cases | Several real bugs / soft failures |
| RTF &lt; 1 on 40 min | **Not demonstrated** (observed ~4.5 RTF on cold 30s Nano run) |
| Test coverage | Unit-heavy; weak on integration / noise / K=1 / pitch / RAM |

**Overall readiness:** **PARTIAL** — suitable for continued iteration; not yet “mentor-submit with confidence.”

---

## 2. Execution path (CLI → report)

```text
classroom-analytics analyze <wav>
  cli.analyze
    runtime.configure_cpu_threads
    [optional skip_asr]
      audio.load_wav → vad.run_vad
    else
      pipeline.p1.run_p1
        load_wav → run_vad → asr.transcribe_waveform|transcribe_segments
        write vad_segments.json, transcript.jsonl, p1_summary.json
    pipeline.p2.run_p2
      windows.make_windows → embeddings.embed_waveforms (ECAPA)
      clustering.cluster_embeddings → timeline.build_timeline
      write speakers.json, timeline.json, p2_summary.json
    pipeline.p3.run_p3
      teacher.identify_teacher (T1/T2/T1+T2)
      optional teacher_eval vs labels/
      write roles.json, teacher_ablation_a2.json
    pipeline.p4.run_p4
      word_assign.assign_words → questions.detect_questions
      metrics.compute_metrics → result.json
    report.write_reports → report.md, report.html

classroom-analytics eval <result.json>
  eval_metrics.evaluate_result → DER, ΔK, talk error, Q F1, RTF tables
```

Primary entry: `src/classroom_analytics/cli.py` (`analyze`, `eval`).

---

## 3. Requirement scorecard

| # | Requirement | Status | Evidence (file / function) |
|---|-------------|--------|----------------------------|
| R1 | Offline CPU-only processing | **PARTIAL** | ASR/ECAPA forced CPU (`asr._torch_device`, `embeddings.load_ecapa` `run_opts={"device":"cpu"}`; CLI rejects non-cpu). **But** first run needs network: `vad._load_silero` (`torch.hub.load`), HF `from_pretrained` / SpeechBrain download. After cache: offline OK. |
| R2 | Mono 16 kHz WAV input | **PASS** | `audio.load_wav` validates; `--force-resample` optional. |
| R3 | Silero VAD | **PASS** | `pipeline.vad.run_vad` / `_load_silero`. |
| R4 | Cohere Transcribe 2 Nano/2B local | **PASS** | `pipeline.asr.load_asr`, `ASR_MODEL_IDS` nano/full; CPU `model.to(device)`. |
| R5 | SpeechBrain ECAPA embeddings | **PASS** | `pipeline.embeddings.embed_waveforms` / `load_ecapa`. |
| R6 | Custom agglomerative clustering | **PASS** | `clustering._average_linkage_merge_history`, `labels_from_history` — no sklearn clusterer API. |
| R7 | Automatic speaker-count estimation | **PARTIAL** | `estimate_k_from_history` exists; heuristics (`n//6` cap, −0.03·(k−1) penalty) are ad hoc; previously produced K=12 on 2-spk 30s before penalty (observed). K=3 classroom fidelity **unproven**. |
| R8 | Teacher ID T1 / T2 / T1+T2 | **PASS** (logic) / **PARTIAL** (robustness) | `teacher.score_t1`, `score_t2`, `identify_teacher`. T2 weak without ASR (`--skip-asr`). No explicit low-confidence abstain. |
| R9 | Timestamp word→speaker + boundaries | **PASS** | `word_assign.assign_words` majority-overlap + boundary flags. |
| R10 | Teacher/student question detection | **PARTIAL** | `questions.detect_questions` **text only**. Pitch path not implemented (DESIGN allowed text/pitch/both; code always `method="text"`). High FP risk (`?` or WH in head). |
| R11 | Talk / silence / questions / wait metrics | **PARTIAL** | `metrics.compute_metrics`, `compute_wait_times`. Scaling talk to VAD budget can distort absolute seconds; wait uses *next segment start* only (not next *student* if silence/teacher fragments intervene oddly — actually skips until `start_s > t_end`, so silence gaps OK; teacher next → unanswered). |
| R12 | JSON + HTML/MD reports | **PASS** | `p4.run_p4` → `result.json`; `report.write_reports`. Schema still **provisional**. |
| R13 | Eval vs hand labels | **PARTIAL** | `eval_metrics.evaluate_result` implements DER-like, ΔK, talk error, Q P/R/F1. Only smoke-tested on synthetic `schemas/example_class_result.json`, not real classroom GT. |
| R14 | RTF &lt; 1 for 40 min | **FAIL** (unmet / unproven) | Observed cold Nano on 30s: `p1_summary` RTF ≈ **4.5** (`asr_s` ≈ 134s). No measured 40-min warm run in repo. |

---

## 4. Confirmed bugs and soft failures

### B1 — Auto-K over-segmentation (High) — *mitigated, not closed*
- **Where:** `clustering.estimate_k_from_history`
- **Repro:** Previously `analyze ... --skip-asr --speaker-count auto` on `opensource_2spk_30s.wav` → **K=12**. After penalty/`n//6` cap → K=2 on same file.
- **Residual risk:** Penalty constants untested on K=3 noisy classroom; can under- or over-estimate.
- **Status:** PARTIAL fix in tree; needs regression tests for K=1/2/3 + noise.

### B2 — Question false positives (High)
- **Where:** `questions.detect_questions` / `_text_question_score`
- **Repro:** Full run on open 30s fixture flagged turns like rhetorical “what can I say?” as questions (`result.json` Q2).
- **Cause:** `is_q` true if `?` **or** (`_WH_AUX` in first 5 tokens and score≥0.5). Mid-turn “what” / trailing `?` in long turns inflate span.
- **Missing:** pitch channel; clause-level split; strip fillers.

### B3 — RTF far above 1 on measured Nano path (Critical for hand-in)
- **Where:** `asr.transcribe_waveform` dominant cost; reported in `p1.run_p1` → `realtime_factor`
- **Repro:** Full analyze 30s open fixture; inspect `outputs/.../p1_summary.json` (`realtime_factor` ~4.5 cold).
- **Risk:** 40-min class at similar rate → hours, fails assignment target unless warm + optimization proven.

### B4 — Zero / weak embeddings can pollute clusters (Medium)
- **Where:** `embeddings.embed_waveforms` leaves **zero vectors** for windows &lt; `min_samples`; `p2.run_p2` RMS filter helps but zeros still possible if batch edge cases.
- **Effect:** Zero rows L2-norm skip → zeros in matrix; nearest-centroid assignment unstable.
- **Missing test:** all-near-silent / noisy windows.

### B5 — UNKNOWN words coerced in JSON role (Medium)
- **Where:** `p4._word_json` forces `role` to `teacher|student` even if `AssignedWord.role == "unknown"`.
- **Effect:** Schema consumers cannot see UNKNOWN role; talk metrics exclude UNKNOWN speech (OK) but transcript roles lie.

### B6 — Teacher talk-time eval can disagree with timeline (Medium)
- **Where:** `eval_metrics.evaluate_result` prefers `metrics.teacher_talk_s` when labelled range ≈ full duration.
- **Effect:** If `compute_metrics` scaled teacher_s to VAD budget, eval error uses scaled value vs GT absolute — **inflates/deflates** talk-time error vs pure timeline overlap.

### B7 — Pitch detection not implemented (Medium vs brief)
- **Where:** `questions.detect_questions` ignores `method` for pitch; always emits `"text"`.
- **Brief:** “from the text, the voice's pitch, or both” — text-only satisfies “or” literally but DESIGN promised optional pitch; scoring may expect attempt.

### B8 — First-run not offline (High vs “fully offline” wording)
- **Where:** `vad._load_silero`, HF/transformers, SpeechBrain `from_hparams`
- **Repro:** Clear torch/HF caches → analyze fails without network (observed earlier: “no internet connection and the repo could not be found in the cache”).
- **Mitigation needed:** document vendoring / pre-download script; optional local `savedir`.

### B9 — Wait-time edge: overlapping Q end with same-frame student (Low)
- Uses `seg.start_s > t_end` strict; student starting exactly at `t_end` ignored → possible unanswered.

### B10 — `_uniform_indices` ignores `rng` (Low)
- **Where:** `clustering._uniform_indices` — `rng` unused; comment claims jitter. Deterministic linspace only.

---

## 5. Clustering behaviour (K=1 / 2 / 3 / noise)

| Scenario | Code path | Assessment |
|----------|-----------|------------|
| K=1 | `n==1` early return; auto can return 1 if silhouette weak | **Untested** in pytest for mono-speaker audio |
| K=2 | `fixed2`; auto after fix on 2-spk fixture | **Works** in observed run |
| K=3 | `oracle_k=3` or auto | **No dedicated test**; 3-spk fixture only run with `fixed2` (forces 2) — under-clusters by design in that run |
| Noise | RMS gate in `p2.run_p2`; no noise-injection tests | **Gap** |

Agglomerative on ≤300 windows is O(N²)–O(N³)-ish nested loops — CPU risk on long lessons even with cap.

---

## 6. Teacher identification / low confidence

| Item | Assessment |
|------|------------|
| T1 talk-share + early floor | Implemented (`score_t1`) |
| T2 questions/lexicon | Implemented; **needs words** |
| T1+T2 tie-break | Implemented; often logs `used_rule="T1"` when no tie |
| Low confidence | **No** score margin / “unknown teacher” path |
| Biggest-cluster-only | Not sole rule — **PASS** vs ground rule |

---

## 7. Overlap / boundary words

| Item | Assessment |
|------|------------|
| Majority overlap | `word_assign.assign_words` — **PASS** (unit tested) |
| Tie → mid → teacher → id | Present |
| Overlapping simultaneous speakers | **Cannot unmix** — windows assume one speaker (documented in `FAILURES.md`) — expected FAIL mode |
| Tests | Boundary majority + silence UNKNOWN — present; multi-overlap stress missing |

---

## 8. Metrics math notes

| Metric | Implementation | Issue |
|--------|----------------|-------|
| Talk % | speech / duration | After optional **scale** to `dur - silence_vad` — percents ≈100 but **seconds altered** |
| Silence | VAD complement | Can disagree with timeline holes |
| Distinct students | `total_speech ≥ min_student_s` (3s) | Short student turns dropped from count |
| Wait | mean gaps teacher-Q → next student seg | OK; unanswered separate |
| Longest teacher | gap_tol 0.5s merge | OK |

---

## 9. Evaluation metrics vs definitions

| Metric | Definition used | Verdict |
|--------|-----------------|--------|
| DER | Frame FA+MISS+SPKERR / GT speech frames; collar on GT boundaries | **Reasonable DER-like**; not NIST `md-eval` bit-identical; FA included in numerator (common). Collar ignores near boundaries only for GT edges — OK-ish. |
| Speaker-count error | pred unique SPK − GT unique labels | **PASS** simple |
| Teacher talk error | \|pred − gt\| seconds | **PARTIAL** if metrics scaling used |
| Question P/R/F1 | IoU≥0.5 **or** midpoint in GT; role match | **PASS** per DESIGN proposal; midpoint match is lenient (↑ FP credit) |
| RTF | `meta.realtime_factor` from P1 wall/duration | **PASS** as reported; often **P1-only**, not full P1–P5 wall |

`_iou` uses covering span as union — correct for overlapping intervals; non-overlap → IoU 0.

---

## 10. Tests inventory and gaps

**Present (36 pytest):** audio validate, language tags, VAD merge, clustering blobs, teacher rules, P4 assign/wait, report render, eval fixture, runtime threads, CLI smoke.

**Missing (priority):**

1. Integration: CLI analyze on fixture WAV (skip-asr + full) → artifact presence  
2. Auto-K regression: 2-spk → K≈2; mono → K=1; 3-blob → K=3  
3. Noisy / low-SNR synthetic windows  
4. Question FP: rhetorical WH / mid-turn “what”  
5. Question FN: ASR without `?` but pedagogic prompt  
6. Pitch path (once implemented)  
7. DER unit cases with known FA/MISS/ERROR frames  
8. RTF / peak RSS measurement harness (not asserting &lt;1 blindly)  
9. Offline mode: hub offline after cache  
10. `word_assign` triple-speaker straddle  
11. Empty VAD / empty transcript / empty segments error paths  
12. `asr_model=full` load path smoke (optional, heavy)

---

## 11. CPU / RAM risks

| Risk | Detail |
|------|--------|
| ASR | Dominant cost; Nano ~3.5–4 GB; **full 2B ~13 GB** — dangerous on 8 GB laptops (`--asr-model full`) |
| ECAPA batch | `batch_size=8`; OK |
| Clustering | Worst on 300 windows nested pairwise — may spike CPU on long lessons |
| Thread cap | `runtime.configure_cpu_threads` defaults min(4, CPUs) — good |
| Global model caches | In-process globals for ASR/ECAPA — fine for CLI; memory sticky until process exit |
| Long audio ASR | Full-file path loads entire waveform into processor — **RAM risk** on 40–120 min |

---

## 12. Privacy / temp / git

| Check | Verdict |
|-------|---------|
| `.gitignore` wav/mp3/`data/raw`/`outputs`/caches | **PASS** |
| `scripts/check_privacy.py` | **PASS** (smoke OK previously) |
| Logging audio paths | CLI prints paths to stderr — local OK; don’t paste logs publicly |
| Temp files | No obvious tempfile audio dumps; artifacts under `outputs/` gitignored |
| Labels only in repo | Templates only — **PASS** pattern |

---

## 13. Incomplete / placeholder behaviours (not empty stubs)

| Item | Nature |
|------|--------|
| Pitch questions | Reserved, not built |
| Mentor JSON | Provisional schema |
| `--skip-asr` | Intentional; zeros words/questions |
| Product name “InteractIQ” | Not in package name (`classroom-analytics`) — cosmetic |
| 3 real recordings + ≥10 min GT | Hand-in data gap, not code |

No `NotImplementedError` stubs remain on the main analyze path (eval implemented).

---

## 14. Priority improvements

### Critical
1. Prove **warm** Nano RTF &lt; 1 on ≥10–40 min audio; profile ASR chunking / threads / precision.  
2. Pre-download / vendor models so “offline” is enforceable.  
3. Lock mentor JSON schema.

### High
4. Harden auto-K (tests K=1/2/3; noise); expose confidence.  
5. Fix question detector FPs (clause split; require turn-initial interrogative or `?`).  
6. Stop coercing UNKNOWN → student in `result.json` words.  
7. Eval talk-time from timeline overlap only (ignore scaled metrics).

### Medium
8. Optional lightweight pitch on last 200–300 ms of candidate turns.  
9. Filter near-zero embeddings before clustering.  
10. Integration tests on open fixtures.  
11. Peak RSS logging in `p1_summary` / README fill-in.

### Low
12. Use `rng` in `_uniform_indices` or drop param.  
13. Wait-time `>=` boundary.  
14. Rename branding InteractIQ vs CLI if required by mentor.

---

## 15. Recommended implementation order (after approval)

1. **Perf spike:** warm-cache Nano on 5–10 min then 40 min; log stage RTF; decide chunking/quantization.  
2. **Offline pack:** script to prefetch Silero + Nano + ECAPA into local dirs; document `HF_HUB_OFFLINE=1`.  
3. **Question detector v1.1** + unit tests for FP/FN.  
4. **Auto-K regression suite** (synthetic embeddings).  
5. **JSON/eval consistency** (UNKNOWN role; talk-time from timeline).  
6. **Integration pytest** on `data/raw/opensource_*.wav` (skip if missing).  
7. **Pitch optional** if mentor weights it.  
8. Real classroom labels + ablation A1 table + hand-in.

---

## 16. Approval gate

No source changes were made in this audit (except creating this report file).

**Approve to proceed with fixes?** Prefer stating which priority band to tackle first (Critical / High / Medium), or “implement section 15 order.”
