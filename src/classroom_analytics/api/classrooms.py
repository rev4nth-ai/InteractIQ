"""Classroom records. Local JSON remains readable if the database is unavailable."""

from __future__ import annotations

import json
import logging
import threading
import uuid
from typing import Any

from classroom_analytics.api.sessions import utc_now
from classroom_analytics.api.settings import data_dir
from classroom_analytics.files import swap_in

_LOCK = threading.RLock()
log = logging.getLogger("interactiq.api")


def _path():
    return data_dir().parent / "classrooms.json"


def _read() -> list[dict[str, Any]]:
    path = _path()
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return list(payload.get("classrooms") or [])


def _write(rows: list[dict[str, Any]]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"classrooms": rows}, indent=2), encoding="utf-8")
    swap_in(tmp, path)


def list_classrooms() -> list[dict[str, Any]]:
    with _LOCK:
        rows = _read()
    # A replaced or second server has no local file. The database still knows them.
    try:
        from classroom_analytics.api.db import list_classroom_docs

        known = {row.get("classroom_id") for row in rows}
        rows.extend(row for row in list_classroom_docs() if row["classroom_id"] not in known)
    except Exception as exc:  # noqa: BLE001
        log.warning("classroom database read failed: %s", type(exc).__name__)
    rows.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return rows


def create_classroom(
    name: str,
    *,
    subject: str | None = None,
    teacher_name: str | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    doc = {
        "classroom_id": uuid.uuid4().hex,
        "name": name.strip() or "Untitled classroom",
        "subject": subject,
        "teacher_name": teacher_name,
        "owner_user_id": owner_user_id,
        "members": [{"user_id": owner_user_id, "role": "teacher"}] if owner_user_id else [],
        "created_at": utc_now(),
        "updated_at": utc_now(),
    }
    with _LOCK:
        rows = _read()
        rows.append(doc)
        _write(rows)
    try:
        from classroom_analytics.api.db import upsert_classroom

        upsert_classroom(doc)
    except Exception:
        pass
    return doc


def get_classroom(classroom_id: str) -> dict[str, Any]:
    with _LOCK:
        rows = _read()
    # The local file comes first, as in list_classrooms. The database is asked only for the others.
    for row in [r for r in rows if r.get("classroom_id") == classroom_id] or list_classrooms():
        if row.get("classroom_id") == classroom_id:
            return row
    raise FileNotFoundError(classroom_id)


def set_member(classroom_id: str, user_id: str, role: str | None) -> dict[str, Any]:
    """Add, change, or (with ``role=None``) remove a member."""
    from classroom_analytics.api.db import set_classroom_member, upsert_classroom

    doc = get_classroom(classroom_id)
    upsert_classroom(doc)
    set_classroom_member(classroom_id, user_id, role)
    doc["members"] = [m for m in doc.get("members") or [] if m.get("user_id") != user_id]
    if role:
        doc["members"].append({"user_id": user_id, "role": role})
    with _LOCK:
        rows = _read()
        for index, row in enumerate(rows):
            if row.get("classroom_id") == classroom_id:
                rows[index] = {**row, "members": doc["members"], "updated_at": utc_now()}
                _write(rows)
    return doc


def forget(classroom_id: str) -> None:
    """Drop the local copy after the database rows are gone."""
    with _LOCK:
        _write([row for row in _read() if row.get("classroom_id") != classroom_id])
