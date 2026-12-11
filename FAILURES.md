# Failure cases (BEA-473)

Reproducible / measured modes where the offline CPU pipeline degrades. Update further with authorized classroom runs.

## 1. Overlapping speech / choral answers

**What happens:** Several students answer together; ECAPA windows mix voices.

**How to reproduce (synthetic):** Two overlapping `SpeakerSegment`s with a word spanning both — unit test `test_overlapping_speech_boundary_assignment`. Real choral audio needs classroom WAVs.

**Symptoms:** Under-counted `num_distinct_students`, higher DER speaker-error, student questions merged or missed.

**Why:** Clustering assumes roughly one dominant speaker per short window. Average-linkage cannot unmix simultaneous talkers.

**Impact:** Talk-time and question asker IDs become unreliable during overlap; teacher ID may still be OK if teacher is non-overlapping.

**Mitigations (limited):** Shorter windows hurt embedding stability; better mics / less choral response help more than algorithm tweaks.

## 2. Pathological ASR loops on noisy / ambiguous open audio

**What happens:** Full-file Nano produces runaway repeated tokens (e.g. `"this is the,"` × dozens) on `opensource_3spk_40s.wav`.

**How to reproduce:**

```bash
classroom-analytics analyze data/raw/opensource_3spk_40s.wav -o outputs/_fail --recording-id fail_loop --asr-model nano --language en --speaker-count fixed2
# Inspect transcript.jsonl / result.json word counts (often 200+)
```

**Evidence:** Phase 2/3 audits — full-file ~294 words vs VAD-gated ~24; 165+ full-file word midpoints fell outside VAD speech.

**Impact:** Inflated word counts, bogus questions, huge ASR wall time (RTF ≫ 1). Talk-time from diarization may still be finite.

**Mitigations:** Experimental `--asr-mode per_segment` reduces loop length (not default); do not treat loop tokens as ground truth when comparing modes.

## 3. Wrong language declaration (Mandarin forced to English)

**What happens:** `--language en` on Mandarin audio collapses alignment (historically 2 mega-tokens) and/or labels CJK as confident English.

**How to reproduce:**

```bash
# Bad (unfair)
classroom-analytics analyze data/raw/opensource_2spk_60s.wav -o outputs/_fail --language en --asr-mode full_file

# Fair
classroom-analytics analyze data/raw/opensource_2spk_60s.wav -o outputs/_ok --language zh --asr-mode full_file
```

**Evidence:** `reports/language_validation.md` — `zh` → 158 words labeled `zh`; prior `en` → unusable collapse.

**Impact:** Question detection and T2 lexicon fail; talk-time clustering may still run.

**Mitigations:** Use `--language zh` or `auto`. Tagging now marks declared `en` + CJK as `language_mismatch` (text kept, not redacted). Unsupported Hindi/Telugu still redacted.

## 4. Far-field quiet student + HVAC / room noise (anticipated)

**What happens:** Silero VAD misses short quiet turns; noise windows pollute embeddings.

**Symptoms:** Inflated `silence_pct`, overstated teacher talk %, missed student questions.

**Why:** Far-field SNR is low; VAD and ECAPA were not trained on this classroom geometry.

**Impact:** Same as DESIGN anticipated list — confirm on mentor classroom WAVs when authorized.

## 5. Empty / silent recording (fixed crash path)

**What happens:** No VAD speech → no windows → empty timeline.

**Previously:** `identify_teacher` raised `ValueError` and `analyze` exited 1.

**Now:** Returns `rule=empty_timeline` and writes empty metrics/report (see `tests/test_reliability_e2e.py`).

**Impact:** Graceful empty result; still not a useful classroom summary.

---

Do not treat open-fixture transcripts as classroom accuracy. Replace with measured DER/F1 from labeled mentor recordings when available.
