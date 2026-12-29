"""Evenly spaced video frames with true times, decoded by FFmpeg.

Browser recordings have a variable frame rate and often no frame count, so a time
worked out from a frame number is wrong. FFmpeg uses the time stamps in the file.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np


# Real media files only. A playlist renamed to .mp4 could make FFmpeg open other files.
MEDIA_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,ogg,wav,w64,mp3,flac,aac,avi"
SAFE_INPUT = ("-protocol_whitelist", "file", "-format_whitelist", MEDIA_FORMATS)


class VideoError(RuntimeError):
    """The file has no readable video. The message is safe to show."""

    def __init__(self, message: str, status: str = "missing_video") -> None:
        super().__init__(message)
        self.status = status


def available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def probe(path: Path) -> dict[str, Any]:
    """Size, duration, and how much later the sound starts than the file."""
    command = [
        "ffprobe", "-v", "error", *SAFE_INPUT, "-print_format", "json",
        "-show_entries", "stream=codec_type,width,height,start_time,duration,avg_frame_rate:stream_side_data=rotation:format=start_time,duration",
        str(path),
    ]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    try:
        info = json.loads(done.stdout or "{}")
    except json.JSONDecodeError:
        info = {}
    streams = info.get("streams") or []
    if not streams:
        raise VideoError("The video file could not be opened.", "unreadable")
    video = next((s for s in streams if s.get("codec_type") == "video" and s.get("width")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise VideoError("The file has no video track.")

    def number(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    begins = [t for t in (number(s.get("start_time")) for s in (video, audio) if s) if t is not None]
    first = min(begins, default=0.0)
    width, height = int(video["width"]), int(video["height"])
    rotation = next((int(d["rotation"]) for d in video.get("side_data_list") or [] if "rotation" in d), 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width
    return {
        "width": width,
        "height": height,
        "duration_s": number((info.get("format") or {}).get("duration")) or number(video.get("duration")),
        "has_audio": audio is not None,
        # Sound is converted from its first sample, so its clock starts this much later.
        "audio_delay_s": round((number(audio.get("start_time")) or 0.0) - first, 3) if audio else 0.0,
    }


def sample(path: Path, *, per_second: float, max_width: int = 1280) -> Iterator[tuple[float, np.ndarray]]:
    """Yield ``(seconds since the start of the file, BGR frame)`` at a steady rate."""
    info = probe(path)
    width = min(max_width, info["width"]) // 2 * 2
    height = max(2, round(info["height"] * width / info["width"]) // 2 * 2)
    command = [
        "ffmpeg", "-nostdin", "-loglevel", "error", *SAFE_INPUT, "-i", str(path), "-an", "-sn",
        "-vf", f"fps={per_second}:start_time=0,scale={width}:{height}",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
    ]
    size = width * height * 3
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=size)
    assert process.stdout is not None
    try:
        index = 0
        while True:
            data = process.stdout.read(size)
            if len(data) < size:
                break
            yield index / per_second, np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
            index += 1
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.kill()
        process.wait()
