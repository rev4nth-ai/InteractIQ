# Phase 4 — Language handling and ASR validation

**Status:** complete (ASR default mode unchanged: `full_file`)  
**Fixture:** `opensource_2spk_60s.wav` (60s Mandarin-dominant; never forced to `en` in this phase)  
**Model:** Cohere Transcribe 2 Nano, CPU  
**Raw:** `reports/language_validation_raw.json`  
**Tests:** 69 passing (language tag + metadata coverage added)

---

## Inspection findings (before production tagging change)

| Area | Finding |
|------|---------|
| `SUPPORTED_ASR_LANGUAGES` | Includes `zh`, `ja`, `ko`, … — Mandarin is a **supported** request language |
| Old `tag_language_for_text()` | If declared ∈ supported set, **returned declaration blindly** — CJK + `en` → labeled `en` |
| Old auto path | Non-Latin without unsupported-script hit → **`unsupported`** — so auto+CJK was wrongly redaction-class |
| Unsupported scripts | Hindi/Telugu/… still correctly → `unsupported` |
| ASR metadata | `Word.language` written to `transcript.jsonl`; unsupported replaced with `<unsupported>` |
| Cohere | Does **not** return detected language code; tagging is post-hoc script heuristics only |

**Decision after inspection:** introduce explicit `language_mismatch` for declaration↔script conflicts; map auto+CJK → `zh`; **do not** redact mismatch text; preserve unsupported redaction. No change to default `--asr-mode`.

---

## 1. Four benchmark configurations

Warm ASR (model loaded once per suite). Means of 2 runs. Timestamps: all `ts_ok=True`.

| # | Mode | Language | ASR wall (mean) | ASR RTF (mean) | Words | Word language labels |
|---|------|----------|-----------------|----------------|-------|----------------------|
| 1 | `full_file` | `zh` | 356.5s | **5.94** | 158 | `zh`: 158 |
| 2 | `per_segment` | `zh` | 146.8s | **2.45** | 166 | `zh`: 166 |
| 3 | `full_file` | `auto` | 295.3s | **4.92** | 158 | `zh`: 139, `en`: 19 |
| 4 | `per_segment` | `auto` | 104.2s | **1.74** | 169 | `zh`: 131, `en`: 32, `ja`: 6 |

Notes:
- Configs 1–2 from first suite (declared `zh`; tagging already returned `zh`).
- Configs 3–4 **re-run** after the tagging fix (first auto pass under the old tagger marked CJK as `unsupported` — discarded for labels).
- **RTF remains &gt; 1** in all four. No RTF&lt;1 claim.
- Cold `load_asr`: ~60s (first suite) / ~7.6s (retag suite, warmer cache).

### Performance comparison

- With `language=zh`, gated ASR is **~2.4× faster** than full_file on this 60s clip (speech ratio ~55%).
- `auto` is in the same ballpark as `zh` for wall time (model path similar); tagging differs.
- Gated still faster under `auto` (~1.7 RTF vs ~4.9).

---

## 2. Transcript comparisons

### `full_file` + `zh` vs `per_segment` + `zh`

- Both produce coherent Mandarin dialogue about phone recording / JSON / SRT / embeddings.
- Word counts close (158 vs 166); gated slightly higher token count (segmentation/alignment).
- Scripts: both CJK-dominant with some Latin (`JSON`, `SRT`).
- **Gated-only issue:** English profanity / fillers appear (`What the fuck?`) under `language=zh` — cross-lingual hallucination on some islands; full_file preview stays cleaner Mandarin.
- No evidence here to invent WER; both look usable as Mandarin text relative to the broken prior `language=en` runs (2 mega-tokens).

### `full_file` + `auto` vs `per_segment` + `auto`

- full_file text ≈ same Mandarin body as `zh`; Latin tokens (e.g. JSON) labeled `en` at word level (19).
- Gated again inserts English/Japanese fragments (`Fuck`, `うん`) → more `en`/`ja` labels; stretch-level `full_text_tag` becomes `en` because Latin share is high enough in the mixed string under auto rules.
- **Takeaway:** `auto` is acceptable for full_file Mandarin labeling (`zh` dominant), but gated short islands amplify spurious non-zh tokens.

### vs prior incorrect `language=en` (Phase 2/3)

| | Forced `en` (old) | Fair `zh` / `auto` (this phase) |
|--|-------------------|----------------------------------|
| full_file words | 2 collapsed | 158 aligned |
| Labels | all `en` | `zh` (or zh/en mix on auto) |
| Usefulness | Unusable for talk-time | Usable Mandarin text |

---

## 3. Language-tagging findings

### New behavior (`language_tags.py`)

| Case | Result |
|------|--------|
| Declared `en` + CJK-dominant | `language_mismatch` (text **kept**) |
| Declared `zh` + CJK | `zh` |
| Auto + CJK-dominant | `zh` |
| Mixed Latin + CJK (significant both) + declared `en` | `language_mismatch` |
| Hindi / Telugu | `unsupported` (unchanged; ASR redacts to `<unsupported>`) |
| Empty text | falls back to declaration or `en` |

Spot-check on this fixture’s Mandarin preview:

- declared `en` → `language_mismatch`
- declared `zh` → `zh`
- auto → `zh`

### Correctness issues (remaining)

1. **Script≠language:** CJK→`zh` is a heuristic (Cantonese/Japanese kanji edge cases possible). Not claimed as LID accuracy.
2. **Gated auto / zh islands:** short slices still emit English/JA noise; tagging faithfully labels those tokens — it does not invent that they are Mandarin.
3. **Stretch vs word:** mixed full_text under auto can tag as `en` while most words are `zh`.
4. **Latin tech terms** (`JSON`) inside Mandarin → `en` word labels under auto; expected with script rules.
5. **No Cohere language metadata** to cross-check.

### Serialization

- `transcript.jsonl` still has `language` per word.
- `p1_summary.json` now also counts `num_language_mismatch_words`.
- Unsupported still redacted; mismatch **not** redacted.

---

## 4. Hallucinations (qualitative only)

| Config | Observation |
|--------|-------------|
| full_file zh/auto | Mostly consistent Mandarin; minor duplication (`都能都能`, `向量向量`) |
| per_segment zh/auto | Same core content **plus** English profanity / `Uh...` / Japanese `うん` on some VAD islands |

These are **not** scored as WER. They matter for classroom metrics if gated becomes default later.

---

## 5. Recommended changes

Already applied (tagging only; defaults untouched):

- [x] `LANGUAGE_MISMATCH` constant  
- [x] Conflict-aware `tag_language_for_text()`  
- [x] Auto+CJK → `zh`  
- [x] Preserve unsupported redaction  
- [x] Tests for en+CJK, zh+CJK, mixed, Hindi, Telugu, empty, mismatch metadata  

Still recommended (not done):

1. **CLI / docs:** warn that `--language en` on non-English audio yields `language_mismatch` labels and poor ASR.  
2. **Eval policy:** for Mandarin fixtures always use `zh` or `auto`, never `en`.  
3. **Optional later:** suppress or down-weight gated islands that flip language vs file majority (hallucination guard) — requires approval.  
4. **Keep `full_file` default** until classroom-labeled WAVs compare gated quality under correct language.

---

## Verdict

| Question | Answer |
|----------|--------|
| Was prior Mandarin+`en` fair? | **No** |
| Does `zh` fix labeling? | **Yes** — all words `zh` when declared |
| Does `auto` work on this clip? | **Mostly** on full_file (`zh` dominant); gated noisier |
| Should gated become default? | **Not yet** (RTF&gt;1; extra EN/JA hallucinations) |
| Tagging production change? | **Yes, tagging only** — mismatch state + auto script map; ASR mode default unchanged |
