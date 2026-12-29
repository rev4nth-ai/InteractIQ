"""Slice VAD speech into short overlapping windows for embeddings."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from classroom_analytics.constants import SAMPLE_RATE_HZ
from classroom_analytics.pipeline.vad import VadSegment


@dataclass(frozen=True)
class SpeechWindow:
    id: int
    start_s: float
    end_s: float

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


def make_windows(
    vad_segments: list[VadSegment],
    *,
    window_s: float = 1.5,
    hop_s: float = 0.75,
    min_window_s: float = 0.5,
) -> list[SpeechWindow]:
    """
    Cut each VAD segment into windows of length ``window_s`` with hop ``hop_s``.

    A trailing remnant is kept only if >= ``min_window_s``.
    """
    windows: list[SpeechWindow] = []
    wid = 0
    for seg in vad_segments:
        t = seg.start_s
        while t + min_window_s <= seg.end_s + 1e-9:
            end = min(t + window_s, seg.end_s)
            if end - t < min_window_s - 1e-9:
                break
            windows.append(SpeechWindow(id=wid, start_s=t, end_s=end))
            wid += 1
            if end >= seg.end_s - 1e-9:
                break
            t += hop_s
            if t >= seg.end_s:
                break
    return windows


def extract_window_waveforms(
    waveform: np.ndarray,
    sample_rate: int,
    windows: list[SpeechWindow],
) -> list[np.ndarray]:
    """Return mono float32 slices for each window."""
    if sample_rate != SAMPLE_RATE_HZ:
        raise ValueError(f"expected {SAMPLE_RATE_HZ} Hz")
    out: list[np.ndarray] = []
    n = waveform.shape[0]
    for w in windows:
        i0 = int(round(w.start_s * sample_rate))
        i1 = int(round(w.end_s * sample_rate))
        i0 = max(0, min(i0, n))
        i1 = max(i0, min(i1, n))
        out.append(np.ascontiguousarray(waveform[i0:i1], dtype=np.float32))
    return out


def window_rms(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x), dtype=np.float64)))


def voiced_duration_s(
    waveform: np.ndarray,
    sample_rate: int,
    *,
    frame_s: float = 0.02,
    rms_floor: float = 0.008,
) -> float:
    """Seconds of a window whose short frames are above a low speech-energy floor."""
    if waveform.size == 0 or sample_rate <= 0:
        return 0.0
    hop = max(1, int(round(frame_s * sample_rate)))
    voiced = 0
    frames = 0
    for start in range(0, int(waveform.shape[0]), hop):
        clip = waveform[start : start + hop]
        if clip.size == 0:
            continue
        frames += 1
        if window_rms(clip) >= rms_floor:
            voiced += 1
    return float(voiced * hop) / float(sample_rate)
