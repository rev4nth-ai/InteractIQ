"""Cohere Transcribe 2 (Nano / full) — offline CPU ASR with word timestamps."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

import numpy as np
import torch

from classroom_analytics.constants import (
    ASR_MODEL_IDS,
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

    _processor = processor
    _model = model
    _loaded_model_id = model_id
    return processor, model, model_id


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

    audio = np.ascontiguousarray(waveform, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("waveform must be mono 1-D")

    inputs = processor.apply_transcription_request(
        audio,
        language=language,
        transcript_mode=transcript_mode,
    )
    inputs = inputs.to(device, dtype=model.dtype)

    with torch.inference_mode():
        outputs = model.generate(**inputs, return_alignment_logits=True)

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
            # Stretch-level unsupported OR per-word unsupported script (code-switch).
            word_lang = stretch_lang
            if stretch_lang == UNSUPPORTED_LANGUAGE or (
                tag_language_for_text(wtext, language) == UNSUPPORTED_LANGUAGE
            ):
                word_lang = UNSUPPORTED_LANGUAGE
                display = UNSUPPORTED_TEXT
            else:
                display = wtext
            words.append(
                Word(text=display, start_s=start_s, end_s=end_s, language=word_lang)
            )

    full_text = " ".join(texts).strip()
    if tag_language_for_text(full_text, language) == UNSUPPORTED_LANGUAGE:
        full_text = UNSUPPORTED_TEXT

    return AsrResult(
        words=words,
        full_text=full_text,
        model_id=model_id,
        language_request=language,
    )


def transcribe_segments(
    waveform: np.ndarray,
    sample_rate: int,
    segments: list[tuple[float, float]],
    *,
    asr_model: AsrSize = "nano",
    language: str | None = "en",
    transcript_mode: str = "verbatim",
    min_segment_s: float = 0.35,
) -> AsrResult:
    """
    Transcribe each VAD segment, offsetting timestamps to file time.

    Better for labelling unsupported *stretches*; slower than one full-file pass.
    """
    if sample_rate != SAMPLE_RATE_HZ:
        raise ValueError(f"expected {SAMPLE_RATE_HZ} Hz")

    all_words: list[Word] = []
    text_parts: list[str] = []
    model_id = ASR_MODEL_IDS[asr_model]

    for start_s, end_s in segments:
        if end_s - start_s < min_segment_s:
            continue
        i0 = int(round(start_s * sample_rate))
        i1 = int(round(end_s * sample_rate))
        i0 = max(0, i0)
        i1 = min(waveform.shape[0], i1)
        if i1 <= i0:
            continue
        slice_wav = waveform[i0:i1]
        part = transcribe_waveform(
            slice_wav,
            asr_model=asr_model,
            language=language,
            transcript_mode=transcript_mode,
        )
        model_id = part.model_id
        if part.full_text:
            text_parts.append(part.full_text)
        for w in part.words:
            all_words.append(
                Word(
                    text=w.text,
                    start_s=w.start_s + start_s,
                    end_s=w.end_s + start_s,
                    language=w.language,
                )
            )

    all_words.sort(key=lambda w: (w.start_s, w.end_s))
    return AsrResult(
        words=all_words,
        full_text=" ".join(text_parts).strip(),
        model_id=model_id,
        language_request=language,
    )
