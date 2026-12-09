"""Audio load and validation (mono 16 kHz WAV)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from classroom_analytics.constants import SAMPLE_RATE_HZ


@dataclass(frozen=True)
class AudioData:
    waveform: np.ndarray  # float32 mono, shape (T,)
    sample_rate: int
    duration_s: float
    path: Path


class AudioValidationError(ValueError):
    """Raised when the WAV does not meet assignment input constraints."""


def load_wav(
    path: Path,
    *,
    force_resample: bool = False,
) -> AudioData:
    """
    Load a WAV file.

    By default requires mono 16 kHz (assignment input). With
    ``force_resample=True``, downmixes to mono and resamples to 16 kHz locally
    (still offline; no cloud).
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"audio not found: {path}")

    data, sr = sf.read(str(path), always_2d=True, dtype="float32")
    # data shape: (frames, channels)
    channels = data.shape[1]

    if channels != 1 and not force_resample:
        raise AudioValidationError(
            f"expected mono WAV, got {channels} channels. "
            "Re-export as mono 16 kHz, or pass --force-resample."
        )
    if sr != SAMPLE_RATE_HZ and not force_resample:
        raise AudioValidationError(
            f"expected sample rate {SAMPLE_RATE_HZ} Hz, got {sr} Hz. "
            "Re-export as mono 16 kHz, or pass --force-resample."
        )

    if channels > 1:
        waveform = data.mean(axis=1)
    else:
        waveform = data[:, 0]

    if sr != SAMPLE_RATE_HZ:
        waveform = _resample_linear(waveform, sr, SAMPLE_RATE_HZ)
        sr = SAMPLE_RATE_HZ

    waveform = np.ascontiguousarray(waveform, dtype=np.float32)
    duration_s = float(waveform.shape[0]) / float(sr)
    return AudioData(
        waveform=waveform,
        sample_rate=sr,
        duration_s=duration_s,
        path=path,
    )


def _resample_linear(x: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Lightweight linear resampler (no torchaudio required for validation path)."""
    if orig_sr == target_sr:
        return x
    n_out = int(round(x.shape[0] * target_sr / orig_sr))
    if n_out <= 1 or x.shape[0] <= 1:
        return np.zeros(max(n_out, 0), dtype=np.float32)
    t_old = np.linspace(0.0, 1.0, num=x.shape[0], endpoint=False)
    t_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(t_new, t_old, x).astype(np.float32)


def write_debug_wav(path: Path, waveform: np.ndarray, sample_rate: int = SAMPLE_RATE_HZ) -> None:
    """Optional local debug write (caller must keep under gitignored paths)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), waveform, sample_rate)
