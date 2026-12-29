"""Local audio conversion to mono 16 kHz WAV. No cloud decode."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from classroom_analytics.audio import AudioValidationError, load_wav
from classroom_analytics.constants import SAMPLE_RATE_HZ
from classroom_analytics.api.settings import max_duration_s, min_duration_s
from classroom_analytics.pipeline.video_frames import SAFE_INPUT


CONVERT_TIMEOUT_S = 1200


class AudioPrepareError(ValueError):
    """Raised when an upload cannot be turned into usable classroom audio."""


def convert_to_pipeline_wav(src: Path, dest: Path) -> dict[str, float | int | str]:
    src = Path(src)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not src.is_file() or src.stat().st_size <= 0:
        raise AudioPrepareError("The recording file is empty.")
    try:
        return _convert(src, dest)
    except AudioPrepareError:
        dest.unlink(missing_ok=True)
        raise


def _convert(src: Path, dest: Path) -> dict[str, float | int | str]:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "error",
            *SAFE_INPUT,
            "-i",
            str(src),
            "-t",
            str(max_duration_s() + 5),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE_HZ),
            "-c:a",
            "pcm_s16le",
            str(dest),
        ]
        try:
            failed = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=CONVERT_TIMEOUT_S).returncode != 0
        except subprocess.TimeoutExpired as exc:
            raise AudioPrepareError("The recording took too long to convert.") from exc
        if failed or not dest.is_file():
            # Fall back for already-decodable WAV/FLAC when ffmpeg rejects a container.
            try:
                _soundfile_convert(src, dest)
            except Exception as exc:
                raise AudioPrepareError(
                    "Could not decode the recording into mono 16 kHz WAV."
                ) from exc
    else:
        try:
            _soundfile_convert(src, dest)
        except Exception as exc:
            raise AudioPrepareError(
                "FFmpeg is required to convert browser recordings. Install FFmpeg and retry."
            ) from exc

    return validate_pipeline_wav(dest)


def _check_length(path: Path) -> None:
    """Refuse by the length in the header, before the samples are read into memory."""
    try:
        seconds = float(sf.info(str(path)).duration)
    except (RuntimeError, OSError) as exc:
        raise AudioPrepareError("Could not read the recording.") from exc
    if seconds > max_duration_s():
        raise AudioPrepareError(
            f"Recording is longer than the {max_duration_s() / 60:.0f}-minute limit. Split the class into parts."
        )


def _soundfile_convert(src: Path, dest: Path) -> None:
    _check_length(src)
    audio = load_wav(src, force_resample=True)
    sf.write(str(dest), audio.waveform, SAMPLE_RATE_HZ, subtype="PCM_16")


def validate_pipeline_wav(path: Path) -> dict[str, float | int | str]:
    if Path(path).is_file():
        _check_length(path)
    try:
        audio = load_wav(path, force_resample=False)
    except (AudioValidationError, FileNotFoundError, RuntimeError) as exc:
        raise AudioPrepareError(str(exc)) from exc

    if audio.duration_s < min_duration_s():
        raise AudioPrepareError(
            f"Recording is too short ({audio.duration_s:.2f}s). "
            "Capture at least a brief stretch of class audio."
        )
    peak = float(np.max(np.abs(audio.waveform))) if audio.waveform.size else 0.0
    rms = float(np.sqrt(np.mean(np.square(audio.waveform)))) if audio.waveform.size else 0.0
    if peak < 1e-4 or rms < 1e-5:
        raise AudioPrepareError(
            "The recording contains no usable audio. Check that the shared "
            "tab or microphone actually provided sound."
        )
    clip_frac = (
        float(np.mean(np.abs(audio.waveform) >= 0.99)) if audio.waveform.size else 0.0
    )
    if clip_frac > 0.15:
        raise AudioPrepareError(
            "The recording is severely clipped or distorted. Lower the microphone "
            "or meeting volume and record again."
        )
    return {
        "duration_s": round(audio.duration_s, 3),
        "sample_rate_hz": audio.sample_rate,
        "channels": 1,
        "peak": round(peak, 5),
        "rms": round(rms, 5),
        "clip_fraction": round(clip_frac, 5),
        "clipping_warning": clip_frac > 0.01,
        "format": "wav_pcm_s16le_mono_16khz",
    }
