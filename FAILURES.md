# Failure cases (BEA-473)

Observed / anticipated modes where the offline CPU pipeline degrades. Update with real classroom runs as they land.

## 1. Overlapping speech / choral answers

**What happens:** Several students answer together; ECAPA windows mix voices.

**Symptoms:** Under-counted `num_distinct_students`, higher DER speaker-error, student questions merged or missed.

**Why:** Clustering assumes roughly one dominant speaker per short window. Average-linkage cannot unmix simultaneous talkers.

**Mitigations (limited):** Shorter windows hurt embedding stability; better mics / less choral response help more than algorithm tweaks.

## 2. Far-field quiet student + HVAC / room noise

**What happens:** Silero VAD misses short quiet turns; noise windows pollute embeddings.

**Symptoms:** Inflated `silence_pct`, overstated teacher talk %, missed student questions, possible extra “noise speaker” cluster.

**Why:** Far-field SNR is low; VAD and ECAPA were not trained on this classroom geometry.

**Mitigations:** Closer mic, `--force-resample` only after fixing gain; tune VAD `min_speech_ms` carefully (trade miss vs false alarm).

## 3. Code-switching / unsupported language (Hindi, Telugu, …)

**What happens:** Cohere Transcribe 2 has no Hindi/Telugu; we label clear non-supported scripts as `unsupported`, but Latin “nonsense” hallucinations may remain.

**Symptoms:** Question recall collapses on those turns; T2 teacher lexicon weakens; talk-time from diarization may still be OK.

**Why:** Metrics that depend on text (questions, T2) fail when ASR cannot represent the language; voice clustering does not need text and may still work.

**Mitigations:** Keep unsupported tagging conservative; do not invent fluent English; score questions only on supported-language spans.

---

These three match the DESIGN.md anticipated list and remain the primary hand-in failure write-up until replaced by measured examples from the three class recordings.
