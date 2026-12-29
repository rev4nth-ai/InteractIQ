"""Which stored result a report shows, and which one accuracy is scored against.

Files in a session's analysis directory:

- ``result.json``            raw pipeline output. Never rewritten.
- ``result_automated.json``  raw output plus microphone review and intelligence.
                             Contains no reviewer edits. Accuracy uses this.
- ``corrections.json``       cumulative reviewer correction log.
- ``result_reviewed.json``   automated result with the log applied exactly once.

Sessions analysed before ``result_automated.json`` existed only have
``result_reviewed.json``. If a reviewer already corrected such a session, the
edits are baked into that file and must not be applied a second time. The first
new correction keeps that copy as ``result_legacy_reviewed.json`` and builds on it,
so earlier edits stay visible. Accuracy still uses the uncorrected predictions.
"""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

from classroom_analytics.api import sessions
from classroom_analytics.files import swap_in

AUTOMATED = "result_automated.json"
REVIEWED = "result_reviewed.json"
RAW = "result.json"
CORRECTIONS = "corrections.json"
LEGACY = "result_legacy_reviewed.json"

# Hold this from adding a correction until the corrected copy is saved. Without it, two
# people saving at the same moment lose one of the corrections.
EDITING = threading.RLock()


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, doc: dict[str, Any]) -> None:
    """Replace atomically so a crash cannot leave a half-written report."""
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    swap_in(tmp, path)


def _has_baked_corrections(result: dict[str, Any]) -> bool:
    return bool((result.get("speaker_review") or {}).get("manual_corrections_applied"))


def read_corrections(session_id: str) -> list[dict[str, Any]]:
    path = sessions.analysis_dir(session_id) / CORRECTIONS
    return list(_read(path).get("corrections") or []) if path.is_file() else []


def load_automated(session_id: str) -> dict[str, Any]:
    """Predictions without any reviewer edit. This is what accuracy is measured on."""
    folder = sessions.analysis_dir(session_id)
    if (folder / AUTOMATED).is_file():
        return _read(folder / AUTOMATED)
    if (folder / REVIEWED).is_file():
        reviewed = _read(folder / REVIEWED)
        if not _has_baked_corrections(reviewed):
            return reviewed
    return _read(folder / RAW)


def load_current(session_id: str) -> dict[str, Any]:
    """The result a report shows: automated predictions with corrections applied once."""
    from classroom_analytics.pipeline.speaker_intelligence import apply_corrections

    folder = sessions.analysis_dir(session_id)
    if (folder / LEGACY).is_file():
        result = _read(folder / LEGACY)
    elif not (folder / AUTOMATED).is_file() and _is_legacy_corrected(folder):
        return _read(folder / REVIEWED)
    else:
        result = load_automated(session_id)
    corrections = read_corrections(session_id)
    return apply_corrections(result, corrections) if corrections else result


def _is_legacy_corrected(folder: Path) -> bool:
    return (folder / REVIEWED).is_file() and _has_baked_corrections(_read(folder / REVIEWED))


def add_corrections(session_id: str, new: list[dict[str, Any]], *, replace: bool = False) -> list[dict[str, Any]]:
    """Append to the correction log, or replace it. Returns the full log."""
    folder = sessions.analysis_dir(session_id)
    with EDITING:
        log = read_corrections(session_id)
        if not (folder / AUTOMATED).is_file():
            automated = load_automated(session_id)
            if _is_legacy_corrected(folder):
                write_json(folder / LEGACY, _read(folder / REVIEWED))
                log = []  # already contained in the legacy copy
            write_json(folder / AUTOMATED, automated)
        if replace:
            if (folder / LEGACY).is_file():
                (folder / LEGACY).replace(folder / f"{LEGACY}.superseded")
            log = []
        log = [*log, *new]
        write_json(folder / CORRECTIONS, {"corrections": log})
        return log


def save_reviewed(session_id: str, result: dict[str, Any]) -> None:
    write_json(sessions.analysis_dir(session_id) / REVIEWED, result)


def save_automated(session_id: str, result: dict[str, Any]) -> None:
    write_json(sessions.analysis_dir(session_id) / AUTOMATED, result)
