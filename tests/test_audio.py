"""Audio validation unit tests (no ML models)."""

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from classroom_analytics.audio import AudioValidationError, load_wav
from classroom_analytics.constants import SAMPLE_RATE_HZ


def _write_wav(path: Path, sr: int, channels: int, seconds: float = 0.5) -> None:
    n = int(sr * seconds)
    if channels == 1:
        data = (0.1 * np.sin(2 * np.pi * 440 * np.arange(n) / sr)).astype(np.float32)
    else:
        mono = (0.1 * np.sin(2 * np.pi * 440 * np.arange(n) / sr)).astype(np.float32)
        data = np.stack([mono, mono], axis=1)
    sf.write(str(path), data, sr)


def test_load_mono_16k(tmp_path: Path) -> None:
    path = tmp_path / "ok.wav"
    _write_wav(path, SAMPLE_RATE_HZ, 1)
    audio = load_wav(path)
    assert audio.sample_rate == SAMPLE_RATE_HZ
    assert audio.waveform.ndim == 1
    assert audio.duration_s == pytest.approx(0.5, rel=0.05)


def test_reject_wrong_rate(tmp_path: Path) -> None:
    path = tmp_path / "bad_sr.wav"
    _write_wav(path, 44100, 1)
    with pytest.raises(AudioValidationError, match="sample rate"):
        load_wav(path)


def test_force_resample(tmp_path: Path) -> None:
    path = tmp_path / "stereo44.wav"
    _write_wav(path, 44100, 2)
    audio = load_wav(path, force_resample=True)
    assert audio.sample_rate == SAMPLE_RATE_HZ
    assert audio.waveform.ndim == 1
