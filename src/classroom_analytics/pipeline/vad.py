"""Silero VAD — speech vs silence regions (CPU)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import torch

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


def _load_silero():
    """Load Silero VAD once. Uses torch.hub (cached locally after first download)."""
    model, utils = torch.hub.load(
        repo_or_dir="snakers4/silero-vad",
        model="silero_vad",
        force_reload=False,
        trust_repo=True,
    )
    model.eval()
    get_speech_timestamps = utils[0]
    return model, get_speech_timestamps


def run_vad(
    waveform: np.ndarray,
    sample_rate: int = SAMPLE_RATE_HZ,
    *,
    min_speech_ms: int = 250,
    min_silence_ms: int = 300,
    merge_gap_s: float = 0.2,
) -> list[VadSegment]:
    """
    Detect speech regions with Silero VAD.

    Returns merged segments in seconds.
    """
    if sample_rate != SAMPLE_RATE_HZ:
        raise ValueError(f"Silero path expects {SAMPLE_RATE_HZ} Hz, got {sample_rate}")

    wav = torch.from_numpy(np.ascontiguousarray(waveform, dtype=np.float32))
    model, get_speech_timestamps = _load_silero()

    raw: list[dict[str, Any]] = get_speech_timestamps(
        wav,
        model,
        sampling_rate=sample_rate,
        min_speech_duration_ms=min_speech_ms,
        min_silence_duration_ms=min_silence_ms,
        return_seconds=False,
    )

    segments = [
        VadSegment(start_s=t["start"] / sample_rate, end_s=t["end"] / sample_rate)
        for t in raw
    ]
    return merge_segments(segments, merge_gap_s=merge_gap_s)


def merge_segments(segments: list[VadSegment], merge_gap_s: float = 0.2) -> list[VadSegment]:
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
