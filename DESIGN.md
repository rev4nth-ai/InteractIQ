# DESIGN.md — Classroom Talk-Time Analytics (BEA-473)

**Status:** Draft for mentor / assignee review — **no implementation until approved**  
**Task:** BEA-473 — Offline CLI for teacher vs student talk and questions  
**Mentor:** Vardhan  
**Author intent:** Capture architecture, stage contracts, evaluation, and open questions before coding.

---

## 0. How to read this document

| Marker | Meaning |
|--------|---------|
| **[REQ]** | Confirmed assignment requirement |
| **[PROP]** | Proposed design decision (needs approval or may change) |
| **[OPEN]** | Unresolved; blocked on mentor or data |
| **[PENDING]** | Provisional artifact awaiting mentor schema / scoring alignment |

This document must be updated when requirements change mid-task (adaptation is scored).

---

## 1. Problem statement

### 1.1 Goal **[REQ]**

Build a tool, from scratch, that takes a classroom recording and reports:

- how much the teacher talked,
- how much students talked,
- how many questions each side asked,

so teachers can see how interactive their lessons really are.

The tool runs on an **ordinary laptop CPU** — **no GPU**, **no cloud speech service**.

### 1.2 Why it matters **[REQ]**

Teachers rarely know how talk is shared. A class can feel interactive while the teacher speaks for most of the period, answers their own questions before anyone replies, or hears from the same few students every time. Manual measurement (replay + timing) almost never happens.

ASR alone produces *what* was said, not *who* said it. Classrooms are hard for speaker separation: unknown speaker count, short/quiet student turns, noise, echo, far-field mic. Students are minors — **audio must not leave the laptop**.

### 1.3 Deliverables **[REQ]**

1. Private repository with a **one-command** offline pipeline.
2. **JSON** output (shared format for mentor scoring) + **one-page HTML or Markdown** report for **≥ 3** English-medium class recordings (10–40 minutes).
3. **Evaluation script** + **ground-truth labels** (no audio in repo).
4. **Results table** per recording.
5. **≥ 1 ablation** (e.g. with vs without the speaker-count method).
6. **Three failure cases** and why they fail.
7. **Design doc** written before coding, updated with what changed *(this file)*.
8. **README** with fresh-laptop setup, plus CPU and RAM used.

### 1.4 Hard ground rules **[REQ]**

| Allowed | Forbidden |
|---------|-----------|
| Silero VAD *or* own VAD | Ready-made diarization (pyannote, NeMo, WhisperX diarize, CohereX, “diarize” variants of Transcribe) |
| Cohere **Transcribe 2 Nano** (450M, development) or **Transcribe 2** (2B, final runs) | Cloud speech APIs |
| Pretrained speaker embedding model such as **SpeechBrain ECAPA** | GPUs, Colab |
| **Own code** for steps corresponding to speaker grouping, teacher ID, word↔speaker attach, questions, metrics | Whisper, pyannote, NeMo, WhisperX diarize |
| Offline laptop execution after models are available locally | Putting raw audio / identifiable audio in a public repository |

**[REQ]** Steps that separate speakers, identify the teacher, attach words to speakers, detect questions, and compute metrics **must be our own code**. Ask the mentor before using any library we are unsure about.

**[PROP]** Clustering libraries such as **scikit-learn** or **HDBSCAN** are **not assumed permitted**. Until mentor approval, speaker grouping will be implemented with **explicit, self-written algorithms** (see §5). If mentor later allows a library for a subroutine (e.g. only k-means), that will be recorded as a requirement change in this doc.

---

## 2. End-to-end architecture (offline, CPU-only)

### 2.1 One-command UX **[REQ]** / **[PROP]**

**[REQ]** Input: mono **16 kHz WAV**.  
**[REQ]** Fully offline on laptop CPU at analyze time.  
**[PROP]** CLI shape:

```text
classroom-analytics analyze <recording.wav> \
  --out-dir <dir> \
  --asr-model nano|full \
  --device cpu
```

Produces:

- `result.json` — metrics + structured timeline (shared schema; see §9 **[PENDING]**)
- `report.md` or `report.html` — one-page teacher-facing summary
- optional intermediate artifacts under `--out-dir/cache/` for debugging (not required for scoring)

### 2.2 Pipeline overview

```text
                    ┌─────────────────────────────────────────┐
  mono 16 kHz WAV → │ 1. Validate / load audio                │
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 2. VAD — speech vs silence              │  Silero or own
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 3. ASR — Transcribe 2 Nano / 2          │  words + times + lang
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 4. Windowing — short speech windows     │  OWN
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 5. Embeddings — e.g. SpeechBrain ECAPA  │  pretrained OK
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 6. Clustering + speaker-count estimate  │  OWN (no ready-made diarization)
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 7. Teacher identification               │  OWN + tested rules
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 8. Word → speaker assignment            │  OWN (timestamp rules)
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 9. Question detection                   │  OWN
                    └──────────────────┬──────────────────────┘
                                       ▼
                    ┌─────────────────────────────────────────┐
                    │ 10. Classroom metrics                   │  OWN
                    └──────────────────┬──────────────────────┘
                                       ▼
                         JSON + one-page report
```

**[REQ]** Stages 4–10 (windowing through metrics) are owned logic even when a pretrained embedding or ASR model is used as a black-box feature extractor / transcriptor.

### 2.3 Component map

| Stage | Responsibility | Confirmed tech | Own vs pretrained |
|-------|----------------|----------------|-------------------|
| 1 Load | Mono 16 kHz float PCM | std / soundfile-class tooling **[PROP]** | glue |
| 2 VAD | Speech regions | Silero VAD **[REQ option]** or own | VAD model OK |
| 3 ASR | Words, start/end, language | Cohere Transcribe 2 Nano / 2 **[REQ]** | pretrained |
| 4 Windows | Fixed/adaptive speech chunks | **[PROP]** | own |
| 5 Embed | Speaker vectors | SpeechBrain ECAPA **[REQ allowed]** | pretrained |
| 6 Cluster | Speakers + *K* | **[PROP]** custom | own |
| 7 Teacher | Map cluster → teacher | **[PROP]** evidence rules | own |
| 8 Align | Word ↔ speaker | **[PROP]** | own |
| 9 Questions | Detect + attribute | **[PROP]** | own |
| 10 Metrics | Talk %, wait time, etc. | **[REQ]** list | own |
| 11 Report | JSON + HTML/MD | **[REQ]** | own |
| 12 Eval | vs hand labels | **[REQ]** | own |

---

## 3. Pipeline stages — inputs / outputs

All times are seconds from file start, float. Audio sample rate fixed at **16000 Hz**.

### Stage 1 — Audio validation and load

| | |
|--|--|
| **Input** | Path to `.wav` |
| **Checks [PROP]** | Channels = 1, sample rate = 16000, PCM readable; fail fast with clear error if not |
| **Output** | `waveform: float32[T]`, `duration_s: float`, `sample_rate: 16000` |

**[OPEN]** Whether the tool may *resample/downmix* non-conforming WAVs, or must reject them. Brief says “takes a mono 16 kHz WAV”; default proposal: **reject with instructions**, optional `--force-resample` later if mentor allows.

### Stage 2 — Voice activity detection (VAD)

| | |
|--|--|
| **Input** | Waveform @ 16 kHz |
| **Process [PROP]** | Silero VAD with hop/window per model defaults; merge gaps shorter than `merge_gap_ms`; drop segments shorter than `min_speech_ms` |
| **Output** | `vad_segments: [{start_s, end_s}, ...]` (speech only); implied silence = complement within `[0, duration_s]` |

**Silence** for metrics is derived from the complement of merged speech regions (and optionally from gaps between diarized turns — see §8).

### Stage 3 — Transcription (Cohere Transcribe 2)

| | |
|--|--|
| **Input** | Full waveform and/or speech regions |
| **Model [REQ]** | Nano (450M) for development; Transcribe 2 (2B) for final runs when RAM allows |
| **Output [REQ]** | Per word: `text`, `start_s`, `end_s`; plus detected `language` (or equivalent) |
| **Unsupported language [REQ]** | Stretches in unsupported languages (e.g. Hindi, Telugu) are labelled **`unsupported`**, not forced into fluent nonsense |

**[PROP]** Chunk long audio at quiet points (model may auto-split ~35 s); stitch words via timestamps; mark contiguous spans whose detected language ∉ supported 14-language set as `language: "unsupported"` and omit or flag their text for question detection.

**[PROP]** Prefer **verbatim** mode for question/filler cues when the model exposes verbatim vs clean.

### Stage 4 — Short speech windows (for embeddings)

| | |
|--|--|
| **Input** | `vad_segments`, waveform |
| **Process [PROP]** | Slice each VAD segment into windows of length `W` (e.g. 1.5 s) with hop `H` (e.g. 0.75 s); last window may be shorter if ≥ `W_min` (e.g. 0.5 s); discard shorter remnants or pad with zeros **only if** embedding model requires fixed length — prefer discard |
| **Output** | `windows: [{id, start_s, end_s, audio_slice_ref}, ...]` |

Rationale: ECAPA-style embeddings need enough speech for a stable vector; overlapping hops stabilize clustering under noise.

### Stage 5 — Speaker embeddings

| | |
|--|--|
| **Input** | Window waveforms |
| **Model [REQ allowed]** | Pretrained SpeechBrain ECAPA (or mentor-approved equivalent) |
| **Output** | `embeddings: float[N, D]` aligned with windows; L2-normalize **[PROP]** |

**[PROP]** Run entirely on CPU; batch size tuned to RAM (see §11).

### Stage 6 — Clustering and speaker-count estimation

See §4–§5. Output:

```text
window_labels: int[N]          # 0 .. K-1
speakers: [{id, window_ids, total_speech_s}, ...]
K: int
speaker_count_method: str      # for ablation / JSON provenance
```

### Stage 7 — Teacher identification

See §6. Output:

```text
teacher_speaker_id: str        # e.g. "SPK_02"
role_map: { speaker_id: "teacher" | "student" }
```

### Stage 8 — Word → speaker assignment

See §7. Output:

```text
words: [{text, start_s, end_s, language, speaker_id, role}, ...]
turns: [{speaker_id, role, start_s, end_s}, ...]   # optional collapsed turns
```

### Stage 9 — Question detection

See §8. Output:

```text
questions: [{id, asker_role, asker_speaker_id, start_s, end_s, text, method}, ...]
```

### Stage 10 — Metrics + packaging

See §8–§9. Output: JSON + one-page report.

---

## 4. Custom speaker embedding + clustering (no ready-made diarization)

### 4.1 What is allowed vs forbidden

**[REQ]** We may use a **pretrained embedding** model (e.g. SpeechBrain ECAPA).  
**[REQ]** We must **not** call a packaged diarization pipeline that outputs speakers end-to-end.  
**[PROP]** We implement clustering ourselves without assuming **sklearn / HDBSCAN** permission.

### 4.2 Embedding pipeline **[PROP]**

1. VAD → speech-only regions (reduces silence pollution).
2. Window into short chunks (§3 Stage 4).
3. ECAPA forward → vector per window.
4. L2-normalize each vector.
5. Optional: drop windows whose energy or VAD confidence is below threshold (noisy / near-silent).

### 4.3 Similarity

**[PROP]** Use **cosine similarity** (= dot product on L2-normalized vectors). Affinity matrix `A[i,j] = max(0, cos(e_i, e_j))` or raw cosine in `[-1, 1]` with careful thresholding.

### 4.4 Clustering algorithm (own implementation) **[PROP]**

**Primary proposal: agglomerative clustering with average linkage, implemented from scratch.**

1. Treat each window as its own cluster.
2. While > 1 cluster: merge the pair with highest average-linkage cosine similarity.
3. Record merge history (dendrogram heights = similarity at merge, or distance = `1 - similarity`).
4. Cut the tree at a similarity threshold `τ` chosen via speaker-count estimation (§5), yielding labels `0 .. K-1`.

**Why this (vs “call a library”):** Transparent, auditable, mentor-inspectable, no dependency on forbidden diarization stacks, and does not require sklearn if we implement linkage ourselves.

**Fallback / ablation variants [PROP]** (still own code):

- **Single-linkage** agglomerative (more chaining; often worse under noise) — for ablation contrast.
- **Iterative seed + reassignment:** pick seeds with farthest-first traversal; assign windows by cosine; update centroids as normalized means; repeat until stable (Lloyd-style on the sphere). *K* still comes from §5.

**Not used unless mentor approves:** sklearn `AgglomerativeClustering`, HDBSCAN, spectral clustering utilities, pyannote pipelines.

### 4.5 From window labels to speaker turns **[PROP]**

1. Sort windows by `start_s`.
2. Merge consecutive windows with the same label if gap ≤ `turn_merge_gap_s` (e.g. 0.3 s).
3. Produce speaker timeline segments `(speaker_id, start_s, end_s)`.
4. Resolve rare overlaps from hop windows by **majority label in time** or **prefer longer window** at each frame grid (10 ms).

---

## 5. Estimating the number of speakers (*K*)

**[REQ]** Number of speakers is **not given**; we must **estimate it** and **justify how**.

### 5.1 Constraints from classroom domain **[PROP]**

- Expect **1 teacher + unknown students** → *K* ≥ 1, typically 2–15 for a 10–40 min excerpt; hard cap `K_max` (e.g. 12) to avoid over-segmentation on noise.
- Many “speakers” may be brief; over-estimating *K* inflates “distinct students” and harms DER.

### 5.2 Proposed estimator: similarity-gap / dendrogram cut **[PROP]**

Using the agglomerative merge history from §4.4:

1. For each possible cut producing `k ∈ [1, K_max]` clusters, compute an internal validity score:
   - **Mean nearest-centroid cosine** within clusters (compactness), and
   - **Mean between-centroid cosine** (separation).
2. Define `score(k) = within(k) - between(k)` (higher better), or silhouette-like score computed **manually** (no sklearn): for each point, `s_i = (b_i - a_i) / max(a_i, b_i)` with `a_i` mean distance to own cluster, `b_i` mean distance to nearest other cluster; distance = `1 - cosine`.
3. Choose `k* = argmax score(k)` for `k ≥ 2` if `score(2)` clears a minimum margin over `k = 1`; else `k* = 1` (monologue / failed separation).

### 5.3 Secondary signal: eigengap-style affinity (optional ablation) **[PROP]**

Build affinity `A`, degree `D`, normalized Laplacian `L = I - D^{-1/2} A D^{-1/2}`, compute eigenvalues (numpy.linalg). Large gap between `λ_k` and `λ_{k+1}` suggests *k* clusters. **Only as ablation / comparison**, because Laplacian clustering can look like “spectral diarization”; we still assign labels with our agglomerative cut, not a packaged spectral clusterer.

### 5.4 Justification text (for README / report) **[PROP]**

> We estimate speaker count by hierarchical clustering of ECAPA embeddings on VAD speech windows, scoring each candidate *k* with a hand-rolled silhouette on cosine distance, capped at `K_max`. This avoids assuming a known roster while limiting over-segmentation from short noisy windows.

### 5.5 Ablation hook **[REQ]** / **[PROP]**

Ablation A: **automatic *K*** (above) vs **oracle *K*** from ground truth (eval only) vs **fixed *K*=2** (teacher + one student blob). Report DER and speaker-count error for each (see §10, §12).

---

## 6. Teacher identification — evidence-based rules

**[REQ]** Decide which speaker is the teacher from **evidence in the audio or transcript**, and **test the rule**.  
**[REQ]** “The biggest cluster” **without testing** does **not** count.

### 6.1 Rule T1 — Talk-share + early floor **[PROP]**

**Evidence:**

- `talk_share(s) = speech_duration(s) / total_speech`
- `early_floor(s) = speech_duration of s in first T seconds` (e.g. T = 120)

**Score:**

```text
score_T1(s) = 0.7 * talk_share(s) + 0.3 * normalize(early_floor(s))
teacher = argmax_s score_T1(s)
```

**Hypothesis:** Teachers usually open the lesson and hold more floor time than any single student.

### 6.2 Rule T2 — Question asker + lexical cues **[PROP]**

**Evidence from transcript attached after a provisional clustering** (may use a two-pass approach: cluster → temporary word attach → score → finalize teacher):

- Count interrogative turns / `?` / WH-words attributed to each speaker.
- Lexical hits: “everyone”, “class”, “please open”, “today we”, “homework” (lightweight lexicon).
- Penalty if speaker mostly produces short backchannels (“yeah”, “ok”) typical of students.

**Score:**

```text
score_T2(s) = 0.5 * norm(question_count(s))
            + 0.3 * norm(lexical_teacher_hits(s))
            + 0.2 * talk_share(s)
teacher = argmax_s score_T2(s)
```

**Hypothesis:** Teachers ask more pedagogic questions and use classroom management language.

### 6.3 Combining rules **[PROP]**

- **Primary:** T1 for robustness when ASR is weak.
- **Secondary:** If top-two `score_T1` are within margin `δ`, break tie with T2.
- Record `teacher_rule: "T1" | "T2" | "T1+T2"` in JSON provenance.

### 6.4 Evaluation method for teacher ID **[PROP]** / **[REQ spirit]**

On each labelled recording excerpt:

1. Run diarization clustering → speakers.
2. Apply T1 alone, T2 alone, T1+T2.
3. Compare predicted teacher speaker to ground-truth teacher by **Hungarian matching** of speaker timelines (same as DER mapping): after optimal label permutation, check whether the GT teacher cluster is mapped to the predicted teacher.
4. Report **teacher identification accuracy** = fraction of recordings (or of time-weighted sessions) correct.
5. Also report **teacher talk-time absolute error** (required metric family) under each rule — a correct teacher ID should reduce talk-time error.

**[REQ]** Testing the rule is mandatory; results go in the results table / ablation notes.

---

## 7. Timestamp-based word → speaker assignment

**[REQ]** Attach every word to a speaker by timestamp, including words that **straddle a speaker change**.

### 7.1 Speaker timeline

Build a piecewise-constant function `S(t)` from clustered segments on a fine grid (e.g. 10 ms), after resolving window hop conflicts (§4.5).

### 7.2 Non-straddling words **[PROP]**

For word with `[w_start, w_end]`:

- Midpoint rule: `t_mid = (w_start + w_end) / 2` → `speaker = S(t_mid)`.
- Alternative (ablation): majority of grid frames under the word interval.

### 7.3 Straddling / boundary words **[PROP]**

A word **straddles** a speaker change if `S(t)` is not constant on `[w_start, w_end]`.

**Primary rule — majority duration:**

1. Measure duration attributed to each speaker under the word interval.
2. Assign the speaker with **maximum overlap duration**.
3. Ties → prefer speaker at `t_mid`; if still tied, prefer **teacher** if one of the candidates is teacher (stability for pedagogy metrics); else lower speaker id.

**Secondary annotation in JSON [PROP]:**

```text
"boundary": true,
"overlap_speakers": ["SPK_00", "SPK_03"],
"assignment_rule": "majority_overlap"
```

So scoring / debugging can see contested words without dropping them (**[REQ]** every word still gets one speaker).

### 7.4 Words in silence gaps **[PROP]**

If ASR emits a word whose midpoint falls in VAD silence (ASR/VAD mismatch):

1. Assign to nearest speech segment’s speaker within `ε` (e.g. 0.25 s).
2. Else leave `speaker_id: "UNKNOWN"` and exclude from talk-time numerator but keep in transcript dump.

### 7.5 Unsupported-language spans **[REQ]** / **[PROP]**

Words or spans labelled `unsupported` still receive a speaker via the same timestamp rules (voice is still someone’s), but are **excluded from question text detection** and flagged in JSON.

---

## 8. Question detection, wait time, and classroom metrics

### 8.1 Question detection **[REQ]** / **[PROP]**

**[REQ]** Detect questions from **text**, **pitch**, or **both**; attribute each to teacher or a student.

#### Text channel **[PROP]**

A span is a candidate question if any of:

1. Transcript contains `?` in the word sequence for a turn.
2. Turn-initial WH / auxiliary patterns: `who|what|when|where|why|how|which|is|are|do|does|did|can|could|would|will|shall` …
3. Teacher lexicon + rising pedagogical prompts without `?` (ASR often drops `?`).

Operate on **turns**: collapse consecutive words by same `speaker_id` with inter-word gap < `g` (e.g. 0.6 s).

#### Pitch channel **[PROP]**

On the audio of a candidate turn (or final 200–300 ms):

1. Estimate F0 with a simple autocorrelation / YIN-style estimator implemented in-project or via a mentor-approved lightweight DSP helper (**[OPEN]** confirm librosa / torchaudio DSP-only use).
2. If end-of-turn F0 rise exceeds threshold relative to turn median → boost question score.

#### Decision **[PROP]**

```text
is_question = text_score ≥ 1  OR  (text_score ≥ 0.5 AND pitch_rise)
```

Store `method: "text" | "pitch" | "text+pitch"`.

Attribute to `teacher` or `student` via word/turn `role`. Distinct student askers use `asker_speaker_id`.

### 8.2 Wait time **[REQ]**

**Definition [PROP]:** For each **teacher question** ending at `t_q_end`, find the start of the **next student speech** `t_s_start > t_q_end` (from speaker timeline, role=student). Wait = `t_s_start - t_q_end`. If none before next teacher speech or EOS, mark as **unanswered** and exclude from the average (count separately as `teacher_questions_unanswered`).

**Metric:** `wait_time_avg_s` = mean of defined waits.

### 8.3 Classroom metrics **[REQ]**

| Metric | Definition **[PROP]** |
|--------|------------------------|
| `teacher_talk_pct` | 100 × teacher_speech / duration |
| `student_talk_pct` | 100 × all_student_speech / duration |
| `silence_pct` | 100 × silence / duration (VAD non-speech; ensure sum ≈ 100 with overlap policy: speech segments non-overlapping after merge) |
| `num_distinct_students` | Count of clusters labelled student (after merging tiny clusters below `min_student_s` **[PROP]**, e.g. 3 s total) |
| `questions_teacher` | Count of questions with asker_role=teacher |
| `questions_student` | Count with asker_role=student |
| `longest_uninterrupted_teacher_s` | Max contiguous teacher speech stretch allowing internal gaps ≤ `gap_tol_s` (e.g. 0.5 s) |
| `wait_time_avg_s` | As above |

**[PROP]** Also emit absolute seconds for talk/silence for easier eval error computation.

### 8.4 One-page report **[REQ]** / **[PROP]**

Markdown or HTML including:

1. **Talk-time timeline** (stacked or colored bar over lesson time: teacher / student / silence).
2. **Key metrics** table (above).
3. **Three example questions** (prefer mix of teacher + student if available; include timestamps).

---

## 9. Provisional JSON schema **[PENDING — mentor approval]**

> **PENDING:** The mentor’s scoring script defines the shared format. The schema below is a **working proposal** so implementation can proceed after approval. Field names and nesting may change to match Vardhan’s script exactly.

```json
{
  "$schema_comment": "PROVISIONAL — pending mentor approval — BEA-473",
  "schema_version": "0.1.0-provisional",
  "meta": {
    "recording_id": "class_001",
    "audio_path_basename": "class_001.wav",
    "duration_s": 2400.0,
    "sample_rate_hz": 16000,
    "channels": 1,
    "created_at_iso": "2026-04-09T12:00:00+05:30",
    "tool_version": "0.1.0",
    "device": "cpu",
    "models": {
      "vad": "silero",
      "asr": "cohere-transcribe-2.0-nano",
      "embedding": "speechbrain-ecapa"
    },
    "methods": {
      "speaker_count": "agglomerative_silhouette",
      "clustering": "average_linkage_cosine",
      "teacher_rule": "T1+T2",
      "question_method": "text+pitch"
    },
    "realtime_factor": 0.85,
    "privacy": {
      "audio_exported": false,
      "labels_only": true
    }
  },
  "speakers": [
    {
      "speaker_id": "SPK_00",
      "role": "teacher",
      "total_speech_s": 900.0
    },
    {
      "speaker_id": "SPK_01",
      "role": "student",
      "total_speech_s": 120.0
    }
  ],
  "metrics": {
    "teacher_talk_pct": 37.5,
    "student_talk_pct": 22.0,
    "silence_pct": 40.5,
    "teacher_talk_s": 900.0,
    "student_talk_s": 528.0,
    "silence_s": 972.0,
    "num_distinct_students": 6,
    "questions_teacher": 14,
    "questions_student": 9,
    "longest_uninterrupted_teacher_s": 185.0,
    "wait_time_avg_s": 2.4,
    "teacher_questions_unanswered": 3
  },
  "timeline": [
    {"start_s": 0.0, "end_s": 12.4, "speaker_id": "SPK_00", "role": "teacher"},
    {"start_s": 12.4, "end_s": 15.1, "speaker_id": null, "role": "silence"}
  ],
  "words": [
    {
      "text": "What",
      "start_s": 12.01,
      "end_s": 12.18,
      "language": "en",
      "speaker_id": "SPK_00",
      "role": "teacher",
      "boundary": false
    },
    {
      "text": "<unsupported>",
      "start_s": 400.0,
      "end_s": 402.5,
      "language": "unsupported",
      "speaker_id": "SPK_02",
      "role": "student",
      "boundary": false
    }
  ],
  "questions": [
    {
      "id": "Q1",
      "text": "What is the derivative of x squared?",
      "start_s": 12.01,
      "end_s": 14.20,
      "asker_speaker_id": "SPK_00",
      "asker_role": "teacher",
      "method": "text"
    }
  ],
  "report_examples": {
    "example_questions": ["Q1", "Q2", "Q3"]
  }
}
```

**[OPEN]** Confirm with mentor: required top-level keys, speaker id conventions (`T`/`S1` vs `SPK_xx`), whether raw `words` are mandatory for scoring, and float precision.

---

## 10. Ground-truth annotation and evaluation

### 10.1 Ground-truth format **[PROP]** (no audio in repo) **[REQ]**

**[REQ]** Hand-labelled ground truth for **every speaker turn and question** in **at least 10 minutes** of each recording, labels `T`, `S1`, `S2`, …

**Proposed files per recording** (checked into private repo, audio excluded):

#### `labels/<recording_id>.turns.jsonl`

```json
{"start_s": 0.00, "end_s": 8.50, "label": "T"}
{"start_s": 8.50, "end_s": 10.20, "label": "S1"}
{"start_s": 10.20, "end_s": 14.00, "label": "silence"}
```

#### `labels/<recording_id>.questions.jsonl`

```json
{"start_s": 12.01, "end_s": 14.20, "label": "T", "text": "What is the derivative of x squared?"}
{"start_s": 90.00, "end_s": 91.10, "label": "S2", "text": "Is it 2x?"}
```

#### `labels/<recording_id>.meta.json`

```json
{
  "recording_id": "class_001",
  "labelled_range": {"start_s": 0.0, "end_s": 600.0},
  "annotator": "initials",
  "notes": "First 10 minutes; door noise at 3:20"
}
```

### 10.2 Evaluation script outputs **[REQ]**

Compare system output (restricted to labelled time range) to GT and print:

| Metric | Definition **[PROP]** |
|--------|------------------------|
| **DER** | Diarization Error Rate = (FA + MISS + SPEAKER_ERROR) / TOTAL_SPEECH_GT, with collar (e.g. 0.25 s) **[PROP]** |
| **Speaker-count error** | `estimated_K - true_K` (and absolute error) |
| **Teacher talk-time error** | Absolute and relative error on teacher speech seconds / % |
| **Question P / R / F1** | Separately for **teacher** and **student** questions; match if temporal IoU ≥ 0.5 **or** midpoint of pred inside GT interval **[PROP]**; role must match |
| **Real-time factor (RTF)** | `wall_time_process / audio_duration`; **target [REQ]:** 40-minute class processed in **under 40 minutes** ⇒ **RTF < 1.0** on the stated laptop |

### 10.3 Results table **[REQ]**

Per recording: DER, |ΔK|, teacher talk-time error, question F1 (teacher / student), RTF, CPU model, RAM, ASR model size (Nano vs 2B), speaker-count method, teacher rule.

---

## 11. CPU / RAM, performance, privacy

### 11.1 Compute constraints **[REQ]**

- **CPU only** — no CUDA / MPS acceleration paths enabled in default config.
- **No Colab**, no cloud inference APIs at runtime.

### 11.2 Memory budget **[PROP]**

| Component | Rough RAM (order of magnitude) |
|-----------|--------------------------------|
| Transcribe 2 Nano | ~3.5–4 GB peak (float32 reports elsewhere) |
| Transcribe 2 (2B) | ~13 GB class — may be unfit for “ordinary” laptops; use only if machine allows |
| ECAPA + audio buffers | ~0.5–1.5 GB depending on batching |
| Working headroom | OS + Python |

**[PROP]** Default development path: **Nano + small embedding batches**. Document measured peak RSS in README.

### 11.3 Benchmarking plan **[PROP]**

1. Wall-clock per stage (VAD / ASR / embed / cluster / align / questions / report).
2. RTF on each of the three hand-in recordings.
3. Peak RSS via OS tools (`psutil` **[OPEN]** mentor OK?).
4. Thread caps: `OMP_NUM_THREADS`, `torch.set_num_threads` to avoid oversubscription.

### 11.4 Privacy **[REQ]**

- All audio stays on the laptop.
- Repo: **anonymous labels only**; **no raw audio** committed.
- **Raw audio deleted when the task ends.**
- JSON/report use `SPK_*` / `T`/`S*` — no student names.
- README must state: do not upload classroom audio to public remotes or third-party APIs.

### 11.5 Model acquisition **[PROP]**

First-time setup may download open weights (Cohere Transcribe, Silero, SpeechBrain) to a local cache. **Analyze runs must work offline** once cached. Document download steps for a fresh laptop; prefer vendoring instructions over runtime network.

---

## 12. Ablation plan and anticipated failure cases

### 12.1 Ablations **[REQ]** / **[PROP]**

Minimum one; proposed set:

| ID | Variant A | Variant B | What we learn |
|----|-----------|-----------|---------------|
| A1 | Auto *K* (silhouette / dendrogram) | Fixed *K*=2 | Value of speaker-count estimation |
| A2 | Teacher rule T1 | T1+T2 | Value of transcript evidence |
| A3 | Word assign midpoint | Majority overlap on boundaries | Boundary-word impact on talk-time / questions |
| A4 | Questions text-only | text+pitch | Pitch channel usefulness on CPU |

**Hand-in focus [PROP]:** lead with **A1** (explicitly requested example: with vs without speaker-count method) + short note on A2.

### 12.2 Three anticipated failure cases **[REQ]** / **[PROP]**

1. **Overlapping speech / choral answers**  
   Multiple students answer together; ECAPA windows mix speakers → under-counted distinct students, SPEAKER_ERROR in DER. Clustering assumes roughly one dominant speaker per window.

2. **Far-field quiet student + strong HVAC noise**  
   VAD misses short student turns → inflated silence %, missed student questions, teacher talk % overstated. Embedding windows that include noise drift toward a fake “noise speaker.”

3. **Code-switching / unsupported language (Hindi, Telugu, …)**  
   ASR marks spans unsupported or drops punctuation → question recall collapses on those turns; teacher lexical rule T2 weakens. Speaker clustering may still work (voice-based) but metrics tied to text degrade.

*(Document actual observed failures at hand-in; replace or extend these if different modes dominate.)*

---

## 13. Implementation phases

Detailed task lists, deliverables, and exit checklists live in **`PHASES.md`** (source for day-to-day execution). Summary:

| Phase | Scope | Exit criteria |
|-------|--------|----------------|
| **P0** | Repo skeleton, README stub, label + JSON schema templates, `.gitignore` | Installable CLI stub; no audio in git; contracts ready |
| **P1** | Silero VAD + Transcribe 2 Nano + unsupported-language tags | CPU transcript with word timestamps |
| **P2** | Windows + ECAPA + **own** clustering + auto-*K* + ablation A1 hooks | Speaker timeline; `auto` vs `fixed2` |
| **P3** | Teacher rules T1 / T2 + tested evaluation | Teacher ID accuracy on labelled excerpt |
| **P4** | Word→speaker, questions, wait time, metrics, provisional JSON | Full `result.json` |
| **P5** | One-page HTML or Markdown report | Timeline + metrics + 3 example questions |
| **P6** | Eval script, results tables, ablation, failure cases | DER, ΔK, talk-time error, question F1, RTF |
| **P7** | RTF &lt; 1, README (CPU/RAM), privacy pass, DESIGN changelog | Hand-in complete |

**Order:** P0 → P1 → P2 → P3 → P4 → P5 → P6 → P7 (do not skip clustering ownership or teacher-rule tests).

**Implementation:** P0–P7 code/docs complete in-repo. Remaining hand-in work is local: three classroom WAVs, ≥10 min labels each, timed RTF &lt; 1, mentor JSON confirmation (`HANDIN.md`).

---

## 14. Assumptions

1. Input audio for scoring is already mono 16 kHz WAV (**[REQ]**); we do not depend on cloud normalization.
2. English-medium classes may still contain short unsupported-language spans; we must label them, not hallucinate English.
3. “Ordinary laptop” means roughly **≥ 8 GB RAM** for Nano path; 2B model is optional/final only if hardware allows.
4. SpeechBrain ECAPA and Silero VAD remain mentor-acceptable as named in the brief.
5. **sklearn / HDBSCAN are not used** unless later approved; clustering is hand-rolled.
6. Ground truth will be created for ≥ 10 minutes per recording; full-file GT is optional.
7. Requirements may change mid-project; this file is the change log.

---

## 15. Unresolved questions **[OPEN]**

1. Exact **shared JSON schema** for the mentor scoring script.
2. Whether **non-16 kHz / stereo** inputs must be rejected or may be converted locally.
3. Approval for auxiliary libs: `torch` CPU wheels, `transformers`, `speechbrain`, Silero distribution path, `numpy`, `soundfile`, `psutil`, optional `librosa` for F0 only.
4. Approval status of **any** clustering helper (if mentor prefers a named algorithm API).
5. Collar seconds for DER; IoU threshold for question matching.
6. Source and custody of the **three** classroom recordings; naming; deletion checklist at task end.
7. Whether report must be **HTML**, **Markdown**, or either.
8. Verbatim vs clean Transcribe mode for scoring consistency.
9. How aggressive unsupported-language detection should be when the model returns a supported code with high error on Indian languages.

---

## 16. Possible requirement changes (anticipate)

| Change | Impact |
|--------|--------|
| Mandated JSON field rename / nesting | Adapter layer; keep internal dataclass → serializer |
| Ban SpeechBrain; require different embedder | Swap Stage 5 weights; keep clustering API |
| Require pitch-only or text-only questions | Feature flag already in schema `question_method` |
| Stricter RTF (e.g. 0.5) | More Nano-only, downsample windows, reduce hop overlap |
| Provide oracle speaker count at test time | Ablation becomes primary path; auto-*K* still required in write-up |
| Additional language policy | Extend unsupported tagging rules |
| Must emit RTTM for DER | Add exporter beside JSON |

When a change lands: update this section with date, update affected stage I/O, and note behavior changes in README.

---

## 17. Change log

| Date | Change |
|------|--------|
| 2026-04-09 | Initial DESIGN.md drafted from full BEA-473 brief; pending approval; no code. |
| 2026-04-09 | Phases expanded in `PHASES.md`; §13 updated to point there for execution. |
| 2026-04-09 | **P0 complete:** package skeleton, CLI stub, labels/schemas, `.gitignore`, README. Proceeding with provisional JSON pending mentor schema. |
| 2026-04-09 | **P1 implemented:** Silero VAD + Cohere Transcribe 2 (Nano/full) on CPU; unsupported-language tagging; stage artifacts + RTF in `p1_summary.json`. |
| 2026-04-09 | **P2 implemented:** ECAPA embeddings + own average-linkage clustering + auto-*K*; ablation A1 via `--speaker-count`; `speakers.json` / `timeline.json`. |
| 2026-04-09 | **P3 implemented:** Teacher rules T1/T2/T1+T2, `roles.json`, Hungarian eval + ablation A2. |
| 2026-04-09 | **P4 implemented:** Word assign, questions, wait time, metrics, provisional `result.json`. |
| 2026-04-09 | **P5 implemented:** One-page `report.md` + `report.html` (timeline, metrics, example questions). |
| 2026-04-09 | **P6 implemented:** Eval CLI (DER, ΔK, talk-time error, question F1, RTF), results tables, `FAILURES.md`. |
| 2026-04-09 | **P7 polish:** CPU thread caps, README machine/privacy/setup, `HANDIN.md`, privacy check script, ablation template. |
| 2026-12-10 | **P8 started:** repo audit, OSS research, profiler, Silero cache, hybrid auto-K, question sentence rules. Phase 7 metrics preserved. RTF&lt;1 not met (ASR-bound). See `reports/phase8_final_report.md`. |

---

## 18. Approval checkpoint

**Please confirm or correct:**

- [ ] Architecture and stage I/O (§2–§3)
- [ ] Own clustering + *K* estimation without sklearn/HDBSCAN (§4–§5)
- [ ] Teacher rules T1/T2 + evaluation (§6)
- [ ] Word boundary assignment (§7)
- [ ] Questions, wait time, metrics, report (§8)
- [ ] Provisional JSON (§9) — or paste mentor schema to replace
- [ ] GT + eval metrics (§10)
- [ ] CPU/RAM/privacy (§11)
- [ ] Ablation + failure cases (§12)

**Implementation starts only after explicit approval of this document.**
