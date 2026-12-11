#!/usr/bin/env python3
"""
Local audio preparation for InteractIQ (BEA-473).

Accepts a **legally obtained local** media/audio file, converts to mono 16 kHz WAV,
validates integrity, writes provenance sidecar JSON, and never uploads audio.

Does NOT download from YouTube or any cloud. Respect copyright, CC terms, and
YouTube ToS: obtain source files yourself from permitted channels (e.g. OCW/Yale
download pages) before running this script.

Usage (from repo root, venv active):
  python scripts/prepare_audio.py INPUT.wav --recording-id yt_rec_a \\
      --source-url "https://www.youtube.com/watch?v=..." \\
      --title "..." --channel "MIT OpenCourseWare" \\
      --license "CC BY-NC-SA" --out-dir data/raw

Optional clip (seconds, inclusive of start):
  python scripts/prepare_audio.py INPUT.mp4 --recording-id yt_rec_a \\
      --start-s 0 --end-s 2400 --force-resample ...
"""

from __future__ import annotations

import argparse
import json
import sys
import wave
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from classroom_analytics.audio import AudioValidationError, load_wav, write_debug_wav
from classroom_analytics.constants import SAMPLE_RATE_HZ


def _read_any_audio(path: Path) -> tuple[np.ndarray, int]:
    """
    Load audio as float32 mono-capable array + sample rate.

    Prefers soundfile. Falls back to torchaudio if available (local decode only).
    """
    try:
        import soundfile as sf

        data, sr = sf.read(str(path), always_2d=True, dtype="float32")
        return data, int(sr)
    except Exception as sf_err:
        try:
            import torchaudio

            wav, sr = torchaudio.load(str(path))
            data = wav.numpy().T  # (frames, channels)
            return data.astype(np.float32), int(sr)
        except Exception as ta_err:
            raise SystemExit(
                f"Could not decode {path}.\n"
                f"soundfile: {sf_err}\n"
                f"torchaudio: {ta_err}\n"
                "Provide a WAV/FLAC if possible, or install a local decoder."
            ) from ta_err


def _clip(data: np.ndarray, sr: int, start_s: float | None, end_s: float | None) -> np.ndarray:
    n = data.shape[0]
    i0 = 0 if start_s is None else max(0, int(round(start_s * sr)))
    i1 = n if end_s is None else min(n, int(round(end_s * sr)))
    if i1 <= i0:
        raise SystemExit("empty clip after --start-s/--end-s")
    return data[i0:i1]


def _quality_warnings(waveform: np.ndarray, sr: int) -> list[str]:
    warnings: list[str] = []
    if waveform.size == 0:
        return ["empty waveform"]
    peak = float(np.max(np.abs(waveform)))
    rms = float(np.sqrt(np.mean(np.square(waveform))))
    if peak >= 0.99:
        warnings.append(f"possible clipping (peak={peak:.3f})")
    if peak < 1e-4:
        warnings.append("near-silent / empty audio")
    elif rms < 0.01:
        warnings.append(f"low volume (rms={rms:.4f})")
    # Crude silence fraction: frames below 0.005 abs
    silent = float(np.mean(np.abs(waveform) < 0.005))
    if silent > 0.6:
        warnings.append(f"high silence fraction (~{silent*100:.0f}% frames < 0.005)")
    dur = waveform.shape[0] / float(sr)
    if dur < 60:
        warnings.append(f"short duration ({dur:.1f}s) — hand-in prefers 10–40 min clips")
    if dur > 40 * 60:
        warnings.append(
            f"duration {dur/60:.1f} min > 40 min — consider --end-s to clip for hand-in"
        )
    return warnings


def _validate_wav_file(path: Path) -> dict:
    """Open with stdlib wave + soundfile cross-check."""
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        n = wf.getnframes()
        sw = wf.getsampwidth()
    audio = load_wav(path, force_resample=False)
    return {
        "channels": ch,
        "sample_rate_hz": sr,
        "frames": n,
        "sample_width_bytes": sw,
        "duration_s": audio.duration_s,
        "load_wav_ok": True,
        "matches_pipeline": ch == 1 and sr == SAMPLE_RATE_HZ,
    }


def main() -> int:
    p = argparse.ArgumentParser(description="Prepare mono 16 kHz WAV for InteractIQ (local only).")
    p.add_argument("input", type=Path, help="Local audio/video file already obtained legally")
    p.add_argument("--recording-id", required=True, help="e.g. yt_rec_a")
    p.add_argument("--out-dir", type=Path, default=ROOT / "data" / "raw")
    p.add_argument("--source-url", default="", help="Original YouTube/OCW URL (provenance)")
    p.add_argument("--title", default="")
    p.add_argument("--channel", default="")
    p.add_argument("--license", default="unknown", dest="license_name")
    p.add_argument("--start-s", type=float, default=None, help="Clip start (seconds)")
    p.add_argument("--end-s", type=float, default=None, help="Clip end (seconds)")
    p.add_argument(
        "--force-resample",
        action="store_true",
        default=True,
        help="Downmix/resample to mono 16 kHz (default on)",
    )
    args = p.parse_args()

    inp = args.input
    if not inp.is_file():
        print(f"MISSING local file: {inp}", file=sys.stderr)
        print("Obtain audio legally first; this script does not download.", file=sys.stderr)
        return 2

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_wav = out_dir / f"{args.recording_id}.wav"
    out_meta = out_dir / f"{args.recording_id}.provenance.json"

    data, sr = _read_any_audio(inp)
    data = _clip(data, sr, args.start_s, args.end_s)
    if data.ndim == 1:
        data = data[:, None]
    if data.shape[1] > 1:
        waveform = data.mean(axis=1).astype(np.float32)
    else:
        waveform = data[:, 0].astype(np.float32)

    if sr != SAMPLE_RATE_HZ:
        # reuse pipeline linear resampler via temporary write + load_wav force path
        tmp = out_dir / f".tmp_{args.recording_id}_{sr}.wav"
        write_debug_wav(tmp, waveform, sample_rate=sr)
        try:
            audio = load_wav(tmp, force_resample=True)
            waveform = audio.waveform
            sr = audio.sample_rate
        finally:
            if tmp.is_file():
                tmp.unlink()
    else:
        # ensure contiguous
        waveform = np.ascontiguousarray(waveform, dtype=np.float32)

    warnings = _quality_warnings(waveform, SAMPLE_RATE_HZ)
    write_debug_wav(out_wav, waveform, sample_rate=SAMPLE_RATE_HZ)

    try:
        validation = _validate_wav_file(out_wav)
    except (AudioValidationError, Exception) as exc:
        print(f"VALIDATION FAILED: {exc}", file=sys.stderr)
        return 1

    provenance = {
        "recording_id": args.recording_id,
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_path_basename": inp.name,
        "output_wav": str(out_wav.as_posix()),
        "source_url": args.source_url or None,
        "title": args.title or None,
        "channel": args.channel or None,
        "license": args.license_name,
        "clip": {"start_s": args.start_s, "end_s": args.end_s},
        "validation": validation,
        "quality_warnings": warnings,
        "notes": (
            "Audio must remain gitignored under data/raw/. "
            "Do not commit WAV. Do not upload to cloud ASR."
        ),
    }
    out_meta.write_text(json.dumps(provenance, indent=2), encoding="utf-8")

    print(f"Wrote {out_wav}")
    print(f"Wrote {out_meta}")
    print(f"duration_s={validation['duration_s']:.2f} sr={validation['sample_rate_hz']} ch={validation['channels']}")
    for w in warnings:
        print(f"WARN: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
