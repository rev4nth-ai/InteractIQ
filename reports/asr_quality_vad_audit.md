# Phase 3 — ASR quality and VAD coverage audit

**Status:** findings only (no default / algorithm change)  
**Default ASR mode:** `full_file` (unchanged)  
**Experimental mode:** `per_segment`  
**Evidence:** re-run Silero VAD on fixtures + transcripts from `outputs/_vad_gated_bench/`  
**Raw:** `reports/asr_quality_vad_audit_raw.json`  
**Tests added:** `tests/test_asr_quality_vad_audit.py` (full suite now **59 passed**)

This audit does **not** claim WER or ground-truth accuracy. Comparisons are relative (full vs gated) plus VAD timeline heuristics.

---

## 1. VAD coverage results

| Fixture | Duration | Speech (VAD) | Speech ratio | # intervals | # &lt;0.5s | Gap mean / max | After pad+merge | Retained % of file |
|---------|----------|--------------|--------------|-------------|-----------|----------------|-----------------|--------------------|
| `opensource_2spk_30s.wav` | 30.0s | 22.86s | **76.2%** | 2 | 1 | 0.42 / 0.42 | 23.31s (2 int.) | **77.7%** |
| `opensource_2spk_60s.wav` | 60.0s | 32.90s | **54.8%** | 15 | 6 | 1.87 / 7.14 | 37.25s (15 int.) | **62.1%** |
| `opensource_3spk_40s.wav` | 40.0s | 14.25s | **35.7%** | 7 | 1 | 3.56 / 10.63 | 16.20s (7 int.) | **40.5%** |

### Interval notes

**30s**
- Speech marks begin late: first island `6.722–7.198` (0.48s), then `7.618–30.000`.
- ~0–6.7s is treated as non-speech by Silero. Whether that is true silence needs a **manual listen** (not claimed here).
- Padding does not merge the two islands (0.42s gap &gt; pad abutment after ±0.15s).

**60s**
- Many short islands (6 under 0.5s); largest silence gap **7.14s**.
- Two islands produced **empty ASR** after gating: `16.898–17.246`, `45.026–46.014`.

**40s**
- Sparse speech (36%); long leading gap **10.6s** before first island.
- Three islands empty after gated ASR: `4.386–4.862`, `25.442–27.326`, `35.170–39.973`.

---

## 2. Transcript comparison

| Fixture | full_file words | per_segment words | Lexeme types both | Only full | Only gated |
|---------|-----------------|-------------------|-------------------|-----------|------------|
| 30s | 82 | 82 | 50 | 4 | 4 |
| 60s | 2 | 19 | 0 | 2 | 16 |
| 40s | 294 | 24 | 6 | 19 | 14 |

### 30s (English phone dialogue) — mostly same speech

- Content largely overlaps; word counts match.
- **Only in full:** `oh`, `i`, `what`, `can` (ties to phrase `what can I say?`).
- **Only in gated:** `they`, `well`, `kind`, `of` (gated said `we'll kind of say`).
- Repeated bigrams (`new jersey`) appear in both — dialogue repetition, not a loop artifact.
- **Interpretation:** gated is **not** dropping large spans of this clip; differences look like local ASR substitutions, not silence-skipping loss.

### 60s (Mandarin, forced `language=en`) — not a fair quality pair

- full_file collapses alignment into **2** mega-tokens spanning almost the whole file.
- gated yields **19** tokens (CJK chunks + English fillers / profanity).
- Overlap of normalized types is **0** — bag comparison is meaningless here.
- **Interpretation:** mode difference is dominated by **wrong language forcing** and alignment collapse, not by “VAD removed Mandarin speech.”

### 40s (pathological) — gated removes loops, not proven content

- full_file: extreme repeats (`this` ×118, `the` ×78, consecutive `this` runs of 7 and 41).
- gated: 24 words; still messy, but without the multi-hundred-word loop.
- **Interpretation:** most of the full−gated word gap is **hallucinated / looped decode**, not verified missed speech.

---

## 3. Potential hallucinations vs missed speech

### Hallucination / misalignment signals (heuristic)

Heuristic: full_file word midpoint falls **outside** raw VAD speech intervals.

| Fixture | full_file words with midpoint in “silence” | Notes |
|---------|--------------------------------------------|-------|
| 30s | 1 | `Hello?` timed `1.93–6.24` before first VAD at 6.72 — likely **bad timestamps**, because gated still emits opening greetings from audio ≥~6.57s |
| 60s | 2 | The two mega-tokens span nearly the whole file, so midpoints land in gaps — alignment artifact |
| 40s | **165** | Strong evidence much of the 294-word transcript is **not** tied to VAD speech |

**Repeated phrases (full_file 40s):** consecutive `this` (runs of 7 and 41), `I'm gonna` ×4 — classic runaway decode.

**Gated 60s English insertions:** `What the fuck?`, `Fuck`, `Oh my` while source is Mandarin — cross-lingual hallucination under `language=en`.

### Possible missed speech (not verified)

| Observation | Why uncertain |
|-------------|---------------|
| 30s VAD starts at 6.72s | Need listen of 0–6.7s; gated transcript still has greets → may be fine |
| 60s / 40s empty gated islands | Could be non-speech VAD FPs **or** quiet speech ASR missed |
| 40s interval `35.17–end` “missed” vs full | full words there are almost all `this,` — **hallucination removal**, not evidence of lost real speech |

**Bottom line:** On these fixtures, VAD-gated mode primarily **drops silence and pathological full-file output**. It does **not** show a clear pattern of deleting large, shared English content (30s). Claiming “lost genuine speech” would require labeled / manually verified references — not available here.

---

## 4. Boundary analysis

### Per VAD island (gated)

- **30s:** both islands have ASR words; first island is short (0.48s) but kept with padding.
- **60s:** 2/15 islands empty after ASR (short / low-content).
- **40s:** 3/7 islands empty after ASR, including the long final island where full_file looped.

### Padding / merge / duplicates

- Pad=0.15s raised retained audio slightly above raw speech (e.g. 30s speech 22.86s → gated 23.31s ≈ **102% of speech**).
- Overlapping pads merge before ASR (unit-tested); no evidence of systematic duplicate edge words on 30s (equal counts, small lexical drift).
- Words restored to file time passed chronological / bounds checks in Phase 2 bench.

### Clip risk

- First/last words of gated slices sit on interval edges by construction; padding exists to reduce clipping.
- Without frame-level GT, clip loss is **possible but unproven** on these files.
- 30s late VAD start remains the main **coverage** risk to verify by ear.

---

## 5. Language-handling findings

### Mandarin fixture was incorrectly forced to English

Bench / CLI runs used `--language en` on `opensource_2spk_60s.wav` even though content is predominantly **CJK**.

- `zh` **is** in the Cohere supported set (`constants.SUPPORTED_ASR_LANGUAGES`).
- Correct experiment controls would use `--language zh` or `--language auto`, not `en`.

### Unsupported tagging did not fire on CJK under `language=en`

`tag_language_for_text()` returns the **declared** supported language when set, after only checking a fixed “unsupported script” list (Devanagari, Cyrillic, …). **CJK / Hiragana are not in that list** (they map to supported `zh` / `ja`).

Observed labels:

| Fixture | Scripts in transcript | Word `language` labels | `<unsupported>` count |
|---------|----------------------|------------------------|------------------------|
| 60s full | CJK 164, Latin 19 | all `en` | **0** |
| 60s gated | CJK 155, Latin 62 | all `en` | **0** |
| 40s gated | Latin + Hiragana + CJK | all `en` | **0** |

So Mandarin (and Japanese fragments) were presented as **confident English-labeled** words, not as `unsupported`. That violates the audit goal “mark unsupported rather than confident English” for this misuse case — even though CJK is supported when the **request** language is correct.

True unsupported scripts (e.g. Hindi) still redact correctly (existing tests).

---

## 6. Test improvements

Added `tests/test_asr_quality_vad_audit.py` covering:

- Short legitimate speech kept via padding  
- Quiet (low-amplitude) slice extraction  
- Speech after long silence  
- Pause-separated islands  
- Multiple short islands merging under pad  
- Boundary offset preservation / edge words  
- Repeated words after merge (dedupe)  
- Empty / near-empty audio  
- Documented Mandarin+`en` tagging gap  
- Unsupported Indic still redacted  

No production defaults changed.

---

## 7. Recommended changes (do not apply yet)

Ordered by priority; **await approval** before algorithm edits:

1. **Language policy for experiments / CLI docs**  
   - Do not force `en` on non-English fixtures.  
   - For 60s re-bench: `--language zh` and `--language auto` side-by-side.

2. **Tagging gap (optional code change later)**  
   - If declared language is `en` but dominant script is CJK/Hiragana/Hangul, either  
     - retag as that supported code, or  
     - mark `unsupported` when declaration mismatches script.  
   - Keep Hindi/etc. redaction as today.

3. **Manual listen checklist** (human, not automated)  
   - 30s: `0–6.7s` (VAD late start?)  
   - 60s/40s: empty gated islands  
   - Confirm whether gated deletions are silence / noise only.

4. **Keep `full_file` default** until classroom-labeled WAVs show gated WER/DER not worse.

5. **Optional VAD tuning experiment** (separate phase)  
   - Lower `min_speech_ms` / adjust `min_silence_ms` if listen proves missed onsets.  
   - Measure impact on RTF and loops separately.

6. **Hallucination guard (later)**  
   - Flag consecutive identical tokens (e.g. `this`×N) in full_file as low-confidence; do not treat them as GT when scoring gated “deletions.”

---

## Verdict

| Question | Answer on current fixtures |
|----------|----------------------------|
| Is gated mostly removing hallucinations? | **Yes on 40s** (silence-midpoint + loop evidence). **Mostly N/A / language-broken on 60s.** |
| Is gated losing genuine English speech? | **No clear evidence on 30s** (same word count, high overlap). |
| Did VAD drop coverage? | **Possibly** late start on 30s and empty islands elsewhere — **unverified without listening.** |
| Language handling OK? | **No** for Mandarin forced to `en`; labels stay `en` instead of `zh` / unsupported. |
| Change default to gated? | **Not yet.** |

Findings presented; **no ASR/VAD algorithm changes applied** in this phase.
