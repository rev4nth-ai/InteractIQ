"""Replace a file in one step, so that a reader never sees half of it."""

from __future__ import annotations

import time
from pathlib import Path


def swap_in(finished: Path, path: Path) -> None:
    """Move ``finished`` over ``path``. Windows refuses for a moment while somebody reads the old file."""
    for pause_s in (0.01, 0.05, 0.2, 0.5):
        try:
            finished.replace(path)
            return
        except PermissionError:
            time.sleep(pause_s)
    finished.replace(path)
