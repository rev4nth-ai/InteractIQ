"""Silero VAD — speech vs silence regions (CPU).

Defaults tuned for classroom lectures (Phase 10):
- Slightly lower speech threshold + hysteresis (Silero ``neg_threshold``)
  to reduce false silence on continuous teacher talk.
- Longer min-silence and merge gap so brief breaths do not fragment speech.
- Modest speech padding so segment edges keep consonants.

Algorithm source: snakers4/silero-vad ``get_speech_timestamps`` (MIT).
We keep Silero; we do not replace it with WebRTC/SpeechBrain VAD.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from classroom_analytics.constants import SAMPLE_RATE_HZ


@dataclass(frozen=True)
class VadSegment:
    start_s: float
    end_s: float

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s

    def to_dict(self) -> dict[str, float]:
        return {"start_s": self.start_s, "end_s": self.end_s}


_silero_model = None
_silero_get_speech_timestamps = None


def _load_silero():
    """Load Silero VAD once per process (torch.hub disk cache + in-memory reuse)."""
    global _silero_model, _silero_get_speech_timestamps
    if _silero_model is not None and _silero_get_speech_timestamps is not None:
        return _silero_model, _silero_get_speech_timestamps

    import torch  # heavy, and not needed to read a stored report

    model, utils = torch.hub.load(
        repo_or_dir="snakers4/silero-vad",
        model="silero_vad",
        force_reload=False,
        trust_repo=True,
    )
    model.eval()
    get_speech_timestamps = utils[0]
    _silero_model = model
    _silero_get_speech_timestamps = get_speech_timestamps
    return model, get_speech_timestamps


def run_vad(
    waveform: np.ndarray,
    sample_rate: int = SAMPLE_RATE_HZ,
    *,
    min_speech_ms: int = 250,
    min_silence_ms: int = 450,
    merge_gap_s: float = 0.45,
    threshold: float = 0.42,
    neg_threshold: float | None = None,
    speech_pad_ms: int = 90,
) -> list[VadSegment]:
    """
    Detect speech regions with Silero VAD.

    Returns merged segments in seconds.
    """
    if sample_rate != SAMPLE_RATE_HZ:
        raise ValueError(f"Silero path expects {SAMPLE_RATE_HZ} Hz, got {sample_rate}")

    import torch

    wav = torch.from_numpy(np.ascontiguousarray(waveform, dtype=np.float32))
    model, get_speech_timestamps = _load_silero()

    # Silero hysteresis: exit speech only below neg_threshold (default thr-0.15).
    neg = float(neg_threshold) if neg_threshold is not None else max(threshold - 0.15, 0.01)

    kwargs: dict[str, Any] = {
        "sampling_rate": sample_rate,
        "threshold": float(threshold),
        "neg_threshold": neg,
        "min_speech_duration_ms": min_speech_ms,
        "min_silence_duration_ms": min_silence_ms,
        "speech_pad_ms": speech_pad_ms,
        "return_seconds": False,
    }
    raw: list[dict[str, Any]] = get_speech_timestamps(wav, model, **kwargs)

    segments = [
        VadSegment(start_s=t["start"] / sample_rate, end_s=t["end"] / sample_rate)
        for t in raw
    ]
    return merge_segments(segments, merge_gap_s=merge_gap_s)


def merge_segments(segments: list[VadSegment], merge_gap_s: float = 0.45) -> list[VadSegment]:
    """Merge consecutive speech segments separated by less than ``merge_gap_s``."""
    if not segments:
        return []
    ordered = sorted(segments, key=lambda s: s.start_s)
    out: list[VadSegment] = [ordered[0]]
    for seg in ordered[1:]:
        prev = out[-1]
        if seg.start_s - prev.end_s <= merge_gap_s:
            out[-1] = VadSegment(start_s=prev.start_s, end_s=max(prev.end_s, seg.end_s))
        else:
            out.append(seg)
    return out


def segments_to_jsonable(segments: list[VadSegment]) -> list[dict[str, float]]:
    return [asdict(s) for s in segments]
