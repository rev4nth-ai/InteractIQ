"""Private on-disk session store. Audio is never exposed as a public URL."""

from __future__ import annotations

import json
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from classroom_analytics.api.settings import data_dir
from classroom_analytics.files import swap_in

_LOCK = threading.RLock()

STAGES = (
    "uploading",
    "preparing_audio",
    "detecting_speech",
    "transcribing",
    "identifying_speakers",
    "classifying_roles",
    "detecting_questions",
    "calculating_analytics",
    "generating_report",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_session_id() -> str:
    return uuid.uuid4().hex


def session_dir(session_id: str) -> Path:
    if not session_id or any(ch in session_id for ch in ("/", "\\", "..")):
        raise ValueError("invalid session id")
    return data_dir() / session_id


def meta_path(session_id: str) -> Path:
    return session_dir(session_id) / "session.json"


def analysis_dir(session_id: str) -> Path:
    return session_dir(session_id) / "analysis" / session_id


def read_session(session_id: str) -> dict[str, Any]:
    path = meta_path(session_id)
    if not path.is_file():
        raise FileNotFoundError(session_id)
    with _LOCK:
        return json.loads(path.read_text(encoding="utf-8"))


def write_session(doc: dict[str, Any]) -> dict[str, Any]:
    session_id = str(doc["session_id"])
    path = meta_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    payload = json.dumps(doc, indent=2)
    with _LOCK:
        tmp.write_text(payload, encoding="utf-8")
        swap_in(tmp, path)
    return doc


def update_session(session_id: str, **fields: Any) -> dict[str, Any]:
    with _LOCK:
        doc = read_session(session_id)
        doc.update(fields)
        doc["updated_at"] = utc_now()
        written = write_session(doc)
    try:
        from classroom_analytics.api.db import upsert_session

        upsert_session(written)
    except Exception:
        pass
    return written


def create_session(
    title: str,
    *,
    source_type: str = "live_meeting",
    source_platform: str | None = None,
    source_url: str | None = None,
    consent_recording: bool = False,
    classroom_id: str | None = None,
    subject: str | None = None,
    lesson_title: str | None = None,
    topic: str | None = None,
    learning_objectives: list[str] | None = None,
    key_concepts: list[str] | None = None,
    syllabus_text: str | None = None,
    owner_user_id: str | None = None,
    analyse_video: bool = False,
) -> dict[str, Any]:
    session_id = new_session_id()
    now = utc_now()
    doc = {
        "session_id": session_id,
        "title": title.strip() or "Untitled class",
        "status": "created",
        "stage": "ready",
        "completed_stages": [],
        "created_at": now,
        "updated_at": now,
        "duration_s": None,
        "processing_started_at": None,
        "processing_finished_at": None,
        "error": None,
        "upload_name": None,
        "upload_bytes": None,
        "audio_ready": False,
        "analysis_started": False,
        "asr_model": None,
        "device": "cpu",
        "roles_verified": False,
        "source_type": source_type,
        "source_platform": source_platform,
        "source_url": source_url,
        "original_filename": None,
        "audio_format": None,
        "sample_rate_hz": None,
        "channels": None,
        "processing_duration_s": None,
        "diarization_method": None,
        "consent_recording": bool(consent_recording),
        "classroom_id": classroom_id,
        "owner_user_id": owner_user_id,
        "storage_backend": "local_private",
        "audio_object_key": None,
        "video_object_key": None,
        "subject": subject,
        "lesson_title": lesson_title,
        "topic": topic,
        "learning_objectives": list(learning_objectives or []),
        "key_concepts": list(key_concepts or []),
        "syllabus_text": syllabus_text,
        "analyse_video": bool(analyse_video),
    }
    session_dir(session_id).mkdir(parents=True, exist_ok=True)
    written = write_session(doc)
    try:
        from classroom_analytics.api.db import upsert_session

        upsert_session(written)
    except Exception:
        pass
    return written


def list_sessions() -> list[dict[str, Any]]:
    root = data_dir()
    rows: list[dict[str, Any]] = []
    if not root.is_dir():
        return rows
    for path in root.iterdir():
        meta = path / "session.json"
        if not meta.is_file():
            continue
        try:
            doc = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows.append(public_session(doc))
    rows.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return rows


class SessionDeleteError(RuntimeError):
    """Some stored data could not be removed. The session is kept so deletion can be retried."""


def delete_session(session_id: str) -> None:
    """
    Remove private objects, database rows, then the local folder.

    The local folder goes last. If remote data cannot be removed, the session stays
    visible and the caller learns that recordings may still exist, instead of being
    told that everything was deleted.
    """
    from classroom_analytics.api.db import delete_session_row
    from classroom_analytics.api.storage import delete_session_objects, failed_deletions

    path = session_dir(session_id)
    if not path.exists():
        raise FileNotFoundError(session_id)
    try:
        doc = read_session(session_id)
    except (OSError, ValueError):
        doc = {}
    failures = failed_deletions(delete_session_objects(session_id, doc))
    if failures:
        raise SessionDeleteError(f"{len(failures)} private storage object(s) could not be removed.")
    try:
        delete_session_row(session_id)
    except Exception as exc:  # noqa: BLE001
        raise SessionDeleteError("Database records could not be removed.") from exc
    with _LOCK:
        shutil.rmtree(path)


def public_session(doc: dict[str, Any]) -> dict[str, Any]:
    """Session metadata safe to return to the browser. No filesystem paths."""
    return {
        "session_id": doc["session_id"],
        "title": doc.get("title"),
        "status": doc.get("status"),
        "stage": doc.get("stage"),
        "completed_stages": list(doc.get("completed_stages") or []),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
        "duration_s": doc.get("duration_s"),
        "processing_started_at": doc.get("processing_started_at"),
        "processing_finished_at": doc.get("processing_finished_at"),
        "error": doc.get("error"),
        "audio_ready": bool(doc.get("audio_ready")),
        "analysis_started": bool(doc.get("analysis_started")),
        "asr_model": doc.get("asr_model"),
        "device": "cpu",
        "roles_verified": False,
        "mic_reference_bytes": doc.get("mic_reference_bytes"),
        "audio_diagnostics": doc.get("audio_diagnostics"),
        "source_type": doc.get("source_type") or "live_meeting",
        "source_platform": doc.get("source_platform"),
        "source_url": doc.get("source_url"),
        "original_filename": doc.get("original_filename") or doc.get("upload_name"),
        "audio_format": doc.get("audio_format"),
        "sample_rate_hz": doc.get("sample_rate_hz"),
        "channels": doc.get("channels"),
        "processing_duration_s": doc.get("processing_duration_s"),
        "diarization_method": doc.get("diarization_method"),
        "consent_recording": bool(doc.get("consent_recording")),
        "classroom_id": doc.get("classroom_id"),
        "owner_user_id": doc.get("owner_user_id"),
        "storage_backend": doc.get("storage_backend") or "local_private",
        "subject": doc.get("subject"),
        "lesson_title": doc.get("lesson_title"),
        "topic": doc.get("topic"),
        "learning_objectives": list(doc.get("learning_objectives") or []),
        "key_concepts": list(doc.get("key_concepts") or []),
        "reanalysis_of": doc.get("reanalysis_of"),
        "analyse_video": bool(doc.get("analyse_video")),
    }


def mark_stage(session_id: str, stage: str, *, completed: list[str] | None = None) -> None:
    fields: dict[str, Any] = {"stage": stage, "status": "processing"}
    if completed is not None:
        fields["completed_stages"] = completed
    update_session(session_id, **fields)


def infer_progress(session_id: str) -> tuple[str, list[str]]:
    """
    Infer confirmed stages from pipeline artifacts.

    P1 writes VAD and transcript together, so those two stages are confirmed
    only after p1_summary.json exists. P4 writes questions and metrics together.
    """
    run = analysis_dir(session_id)
    completed: list[str] = ["uploading", "preparing_audio"]
    stage = "detecting_speech"
    if (run / "p1_summary.json").is_file() and (run / "vad_segments.json").is_file():
        completed.extend(["detecting_speech", "transcribing"])
        stage = "identifying_speakers"
    if (run / "speakers.json").is_file() and (run / "timeline.json").is_file():
        if "identifying_speakers" not in completed:
            completed.append("identifying_speakers")
        stage = "classifying_roles"
    if (run / "roles.json").is_file():
        if "classifying_roles" not in completed:
            completed.append("classifying_roles")
        stage = "detecting_questions"
    if (run / "result.json").is_file():
        for name in ("detecting_questions", "calculating_analytics"):
            if name not in completed:
                completed.append(name)
        stage = "generating_report"
    if (run / "report.md").is_file() and (run / "result.json").is_file():
        if "generating_report" not in completed:
            completed.append("generating_report")
        stage = "report_ready"
    return stage, completed
