"""Cohere Transcribe 2 (Nano / full) — offline CPU ASR with word timestamps."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

import numpy as np
import torch

from classroom_analytics.constants import (
    ASR_MODEL_IDS,
    LANGUAGE_MISMATCH,
    SAMPLE_RATE_HZ,
    SUPPORTED_ASR_LANGUAGES,
    UNSUPPORTED_LANGUAGE,
    UNSUPPORTED_TEXT,
)
from classroom_analytics.language_tags import tag_language_for_text

AsrSize = Literal["nano", "full"]


@dataclass
class Word:
    text: str
    start_s: float
    end_s: float
    language: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AsrResult:
    words: list[Word]
    full_text: str
    model_id: str
    language_request: str | None  # None = auto-detect prompt


_processor = None
_model = None
_loaded_model_id: str | None = None


def _torch_device() -> torch.device:
    return torch.device("cpu")


def load_asr(asr_model: AsrSize = "nano") -> tuple[Any, Any, str]:
    """Load processor + model on CPU (cached in-process)."""
    global _processor, _model, _loaded_model_id

    model_id = ASR_MODEL_IDS[asr_model]
    if _model is not None and _loaded_model_id == model_id:
        return _processor, _model, model_id

    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    device = _torch_device()
    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(model_id)
    model.to(device)
    model.eval()
    # Prefer inference kernels; avoid accidental grad graph on CPU.
    for p in model.parameters():
        p.requires_grad_(False)

    _processor = processor
    _model = model
    _loaded_model_id = model_id
    return processor, model, model_id


def warmup_asr(asr_model: AsrSize = "nano", *, seconds: float = 1.0) -> float:
    """
    Run a tiny generate+align pass so weight load / one-time kernels are paid
    outside the timed recording window. Returns wall seconds spent.
    """
    import time

    t0 = time.perf_counter()
    n = max(1, int(seconds * SAMPLE_RATE_HZ))
    silence = np.zeros(n, dtype=np.float32)
    transcribe_waveform(silence, asr_model=asr_model, language="en")
    return time.perf_counter() - t0


def transcribe_waveform(
    waveform: np.ndarray,
    *,
    asr_model: AsrSize = "nano",
    language: str | None = "en",
    transcript_mode: str = "verbatim",
) -> AsrResult:
    """
    Transcribe mono 16 kHz float waveform with word timestamps.

    ``language``: one of the 14 supported codes, or None for model auto-detect.
    Cohere does not return the detected language code; we post-tag unsupported
    scripts (see ``language_tags``).
    """
    if language is not None and language not in SUPPORTED_ASR_LANGUAGES:
        raise ValueError(
            f"language={language!r} is not in Cohere supported set "
            f"{sorted(SUPPORTED_ASR_LANGUAGES)}; use None for auto or a supported code."
        )

    processor, model, model_id = load_asr(asr_model)
    device = _torch_device()

    if waveform.dtype == np.float32 and waveform.ndim == 1 and waveform.flags.c_contiguous:
        audio = waveform
    else:
        audio = np.ascontiguousarray(waveform, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("waveform must be mono 1-D")

    inputs = processor.apply_transcription_request(
        audio,
        language=language,
        transcript_mode=transcript_mode,
    )
    inputs = inputs.to(device, dtype=model.dtype)

    # Alignment logits are mandatory for word timestamps / speaker attribution.
    # Keep generation defaults otherwise — do not drop timestamps for speed.
    with torch.inference_mode():
        outputs = model.generate(
            **inputs,
            return_alignment_logits=True,
            use_cache=True,
        )

    # decode may return list[str]
    transcripts = processor.decode(
        outputs.sequences,
        skip_special_tokens=True,
        audio_chunk_index=inputs.get("audio_chunk_index"),
    )
    if isinstance(transcripts, str):
        transcript_list = [transcripts]
    else:
        transcript_list = list(transcripts)

    aligned = processor.align_word_timestamps(
        transcript_list,
        outputs.alignment_logits,
        inputs["attention_mask"],
        language=language,
        audio_chunk_index=inputs.get("audio_chunk_index"),
    )
    if isinstance(aligned, dict):
        aligned_list = [aligned]
    else:
        aligned_list = list(aligned)

    words: list[Word] = []
    texts: list[str] = []
    for item in aligned_list:
        full = item.get("text") or ""
        texts.append(full)
        stretch_lang = tag_language_for_text(full, language)
        chunks = item.get("chunks") or []
        for ch in chunks:
            wtext = (ch.get("text") or "").strip()
            if not wtext:
                continue
            ts = ch.get("timestamp") or (None, None)
            start_s = float(ts[0]) if ts[0] is not None else 0.0
            end_s = float(ts[1]) if ts[1] is not None else start_s
            # Per-word tag (code-switch aware). Only true unsupported is redacted.
            word_lang = tag_language_for_text(wtext, language)
            if stretch_lang == UNSUPPORTED_LANGUAGE or word_lang == UNSUPPORTED_LANGUAGE:
                word_lang = UNSUPPORTED_LANGUAGE
                display = UNSUPPORTED_TEXT
            else:
                if (
                    stretch_lang == LANGUAGE_MISMATCH
                    or word_lang == LANGUAGE_MISMATCH
                ):
                    word_lang = LANGUAGE_MISMATCH
                display = wtext
            words.append(
                Word(text=display, start_s=start_s, end_s=end_s, language=word_lang)
            )

    full_text = " ".join(texts).strip()
    full_tag = tag_language_for_text(full_text, language)
    if full_tag == UNSUPPORTED_LANGUAGE:
        full_text = UNSUPPORTED_TEXT

    return AsrResult(
        words=words,
        full_text=full_text,
        model_id=model_id,
        language_request=language,
    )


def pad_speech_intervals(
    segments: list[tuple[float, float]],
    *,
    pad_s: float,
    duration_s: float,
    min_segment_s: float = 0.35,
) -> list[tuple[float, float]]:
    """
    Expand VAD intervals with context padding, clamp to [0, duration_s],
    drop empty/too-short intervals, and merge overlaps / tiny gaps created by padding.
    """
    if duration_s <= 0:
        return []
    pad = max(0.0, float(pad_s))
    padded: list[tuple[float, float]] = []
    for start_s, end_s in segments:
        if end_s <= start_s:
            continue
        a = max(0.0, start_s - pad)
        b = min(duration_s, end_s + pad)
        if b - a < min_segment_s:
            continue
        padded.append((a, b))
    if not padded:
        return []
    padded.sort(key=lambda x: x[0])
    merged: list[tuple[float, float]] = [padded[0]]
    for a, b in padded[1:]:
        pa, pb = merged[-1]
        # Merge overlap or padding-induced abutment so the same audio is not ASR'd twice.
        if a <= pb + 1e-6:
            merged[-1] = (pa, max(pb, b))
        else:
            merged.append((a, b))
    return merged


def extract_segment_waveform(
    waveform: np.ndarray,
    sample_rate: int,
    start_s: float,
    end_s: float,
) -> tuple[np.ndarray, float]:
    """
    Slice ``[start_s, end_s)`` from ``waveform``.

    Returns ``(slice, actual_start_s)`` where ``actual_start_s`` is the clamped
    timeline origin used for restoring word timestamps.
    """
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    n = int(waveform.shape[0])
    i0 = int(round(start_s * sample_rate))
    i1 = int(round(end_s * sample_rate))
    i0 = max(0, min(n, i0))
    i1 = max(0, min(n, i1))
    if i1 <= i0:
        return np.zeros(0, dtype=np.float32), float(i0) / sample_rate
    return np.ascontiguousarray(waveform[i0:i1], dtype=np.float32), float(i0) / sample_rate


def offset_words_to_timeline(words: list[Word], offset_s: float) -> list[Word]:
    """Shift segment-local word times onto the original recording timeline."""
    return [
        Word(
            text=w.text,
            start_s=w.start_s + offset_s,
            end_s=w.end_s + offset_s,
            language=w.language,
        )
        for w in words
    ]


def dedupe_boundary_words(
    words: list[Word],
    *,
    time_tol_s: float = 0.15,
) -> list[Word]:
    """
    Drop near-duplicate words at padded segment boundaries.

    Keeps chronological order. Two consecutive words are duplicates when
    normalized text matches and start times are within ``time_tol_s``.
    """
    if not words:
        return []
    ordered = sorted(words, key=lambda w: (w.start_s, w.end_s, w.text))
    out: list[Word] = [ordered[0]]
    for w in ordered[1:]:
        prev = out[-1]
        same_text = _norm_word_text(prev.text) == _norm_word_text(w.text)
        close = abs(w.start_s - prev.start_s) <= time_tol_s
        overlaps = w.start_s < prev.end_s + time_tol_s and prev.start_s < w.end_s + time_tol_s
        if same_text and (close or overlaps):
            # Prefer the longer span (usually better alignment).
            if (w.end_s - w.start_s) > (prev.end_s - prev.start_s):
                out[-1] = w
            continue
        out.append(w)
    return out


def _norm_word_text(text: str) -> str:
    return "".join(ch for ch in text.lower().strip() if ch.isalnum() or ch.isspace()).strip()


def transcribe_segments(
    waveform: np.ndarray,
    sample_rate: int,
    segments: list[tuple[float, float]],
    *,
    asr_model: AsrSize = "nano",
    language: str | None = "en",
    transcript_mode: str = "verbatim",
    min_segment_s: float = 0.35,
    pad_s: float = 0.15,
    dedupe_time_tol_s: float = 0.15,
) -> AsrResult:
    """
    Experimental VAD-gated ASR: transcribe padded speech intervals only.

    - Pads each VAD interval, clamps to file bounds, merges overlaps.
    - Skips empty / too-short intervals.
    - Restores word timestamps to the original timeline.
    - Dedupes near-duplicate words at padded boundaries.
    - Empty VAD → empty transcript (no full-file fallback).

    Default full-file path remains ``transcribe_waveform``.
    """
    if sample_rate != SAMPLE_RATE_HZ:
        raise ValueError(f"expected {SAMPLE_RATE_HZ} Hz")

    duration_s = float(waveform.shape[0]) / float(sample_rate) if waveform.size else 0.0
    intervals = pad_speech_intervals(
        segments,
        pad_s=pad_s,
        duration_s=duration_s,
        min_segment_s=min_segment_s,
    )

    model_id = ASR_MODEL_IDS[asr_model]
    if not intervals:
        return AsrResult(
            words=[],
            full_text="",
            model_id=model_id,
            language_request=language,
        )

    all_words: list[Word] = []
    text_parts: list[str] = []

    for start_s, end_s in intervals:
        slice_wav, actual_start = extract_segment_waveform(
            waveform, sample_rate, start_s, end_s
        )
        if slice_wav.size == 0:
            continue
        part = transcribe_waveform(
            slice_wav,
            asr_model=asr_model,
            language=language,
            transcript_mode=transcript_mode,
        )
        model_id = part.model_id
        if part.full_text:
            text_parts.append(part.full_text)
        all_words.extend(offset_words_to_timeline(part.words, actual_start))

    all_words = dedupe_boundary_words(all_words, time_tol_s=dedupe_time_tol_s)
    return AsrResult(
        words=all_words,
        full_text=" ".join(text_parts).strip(),
        model_id=model_id,
        language_request=language,
    )
