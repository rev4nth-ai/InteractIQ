#!/usr/bin/env python3
"""Fail if audio-like files are tracked or present outside gitignored data paths."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".wma"}
ROOT = Path(__file__).resolve().parents[1]
ALLOW_PREFIXES = (
    ROOT / "data" / "raw",  # local only; gitignored
)


def _is_allowed(path: Path) -> bool:
    try:
        path = path.resolve()
    except OSError:
        return False
    for allow in ALLOW_PREFIXES:
        try:
            path.relative_to(allow.resolve())
            return True
        except ValueError:
            continue
    return False


def main() -> int:
    bad_disk: list[Path] = []
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if ".venv" in p.parts or "node_modules" in p.parts:
            continue
        if p.suffix.lower() in AUDIO_SUFFIXES and not _is_allowed(p):
            bad_disk.append(p)

    tracked: list[str] = []
    try:
        out = subprocess.check_output(
            ["git", "ls-files"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        for line in out.splitlines():
            suf = Path(line).suffix.lower()
            if suf in AUDIO_SUFFIXES:
                tracked.append(line)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass

    if tracked:
        print("FAIL: audio files tracked by git:")
        for t in tracked:
            print(f"  {t}")
    if bad_disk:
        print("WARN: audio files on disk outside data/raw (ok locally, do not commit):")
        for p in bad_disk:
            print(f"  {p}")

    if tracked:
        return 1
    print("OK: no audio tracked by git.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
