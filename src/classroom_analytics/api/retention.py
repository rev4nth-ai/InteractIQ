"""Delete old class recordings and keep the reports.

Nothing is deleted automatically. Run it to see what is due, then again with ``--apply``:

    python -m classroom_analytics.api.retention --days 90
    python -m classroom_analytics.api.retention --days 90 --apply
"""

from __future__ import annotations

import argparse
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from classroom_analytics.api import sessions
from classroom_analytics.api.settings import data_dir
from classroom_analytics.api.storage import delete_private_object, failed_deletions


def _size(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder.is_dir() else 0


def due(days: int, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Finished sessions older than ``days`` that still hold sound or video."""
    limit = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    rows = []
    for row in sessions.list_sessions():
        doc = sessions.read_session(row["session_id"])
        if doc.get("status") in {"processing", "created"} or datetime.fromisoformat(str(doc["created_at"])) > limit:
            continue
        held = sum(_size(sessions.session_dir(doc["session_id"]) / name) for name in ("uploads", "audio"))
        if held or doc.get("audio_object_key") or doc.get("video_object_key"):
            rows.append({"session_id": doc["session_id"], "created_at": doc["created_at"], "bytes": held})
    return rows


def remove_media(session_id: str) -> bool:
    """Remove the sound and video of one session everywhere. False when some copy may remain."""
    doc = sessions.read_session(session_id)
    keys = [("audio", doc.get("audio_object_key")), ("video", doc.get("video_object_key"))]
    if failed_deletions([delete_private_object(kind, str(key)) for kind, key in keys if key]):
        return False
    for name in ("uploads", "audio"):
        shutil.rmtree(sessions.session_dir(session_id) / name, ignore_errors=True)
    sessions.update_session(
        session_id, audio_object_key=None, video_object_key=None, audio_ready=False, media_deleted_at=sessions.utc_now()
    )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, required=True, help="keep recordings of the last DAYS days")
    parser.add_argument("--apply", action="store_true", help="really delete; without it nothing changes")
    options = parser.parse_args()
    if options.days < 1:
        parser.error("--days must be 1 or more")
    rows = due(options.days)
    for row in rows:
        done = "would delete" if not options.apply else "deleted" if remove_media(row["session_id"]) else "NOT DELETED, try again"
        print(f"{row['session_id']}  {row['created_at'][:10]}  {row['bytes'] / 1e6:8.1f} MB  {done}")
    print(f"{len(rows)} recording(s) older than {options.days} days in {data_dir()}. Reports are kept.")


if __name__ == "__main__":
    main()
