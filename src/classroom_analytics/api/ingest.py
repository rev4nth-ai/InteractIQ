"""Common recording ingestion. Every source becomes a private session upload."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import HTTPException, UploadFile

from classroom_analytics.api import sessions
from classroom_analytics.api.settings import ALLOWED_CONTENT_TYPES, ALLOWED_SUFFIXES, max_upload_bytes


MIN_FREE_BYTES = 3 * 1024**3


def ensure_space(folder: Path) -> None:
    """Keep room for conversion and for other classes."""
    probe = folder
    while not probe.exists():
        probe = probe.parent
    if shutil.disk_usage(probe).free < MIN_FREE_BYTES + max_upload_bytes():
        raise HTTPException(status_code=507, detail="The server is low on storage. Tell your administrator before you record.")


def clear_uploads(folder: Path) -> None:
    """A new upload replaces the earlier one, whatever its type."""
    for old in folder.glob("*"):
        old.unlink(missing_ok=True)


def ensure_can_receive(doc: dict) -> None:
    """Refuse before reading the upload."""
    if not doc.get("consent_recording"):
        raise HTTPException(
            status_code=403,
            detail="Recording consent is required before a classroom recording can be stored.",
        )
    if doc.get("status") in {"processing", "completed"}:
        raise HTTPException(status_code=409, detail="This session already has a recording in analysis.")


async def store_upload(
    session_id: str,
    file: UploadFile,
    *,
    mic: UploadFile | None = None,
    source_type: str | None = None,
) -> dict:
    ensure_can_receive(sessions.read_session(session_id))

    filename = Path(file.filename or "recording.webm").name
    suffix = Path(filename).suffix.lower() or ".webm"
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=415, detail="Unsupported recording format.")
    if content_type not in ALLOWED_CONTENT_TYPES and content_type != "":
        raise HTTPException(status_code=415, detail="Unsupported recording content type.")

    folder = sessions.session_dir(session_id) / "uploads"
    ensure_space(folder)
    clear_uploads(folder)
    dest = await _write_limited(file, folder / f"recording{suffix}")
    size = dest.stat().st_size
    mic_bytes = 0
    if mic is not None and mic.filename:
        mic_name = Path(mic.filename).name
        mic_suffix = Path(mic_name).suffix.lower() or ".webm"
        if mic_suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(status_code=415, detail="Unsupported microphone reference format.")
        mic_dest = await _write_limited(
            mic,
            sessions.session_dir(session_id) / "uploads" / f"mic{mic_suffix}",
            empty_ok=True,
        )
        mic_bytes = mic_dest.stat().st_size if mic_dest.is_file() else 0

    fields = {
        "status": "uploaded",
        "stage": "uploading",
        "completed_stages": ["uploading"],
        "upload_name": filename,
        "original_filename": filename,
        "upload_bytes": size,
        "mic_reference_bytes": mic_bytes or None,
        "error": None,
    }
    if source_type:
        fields["source_type"] = source_type
    return sessions.update_session(session_id, **fields)


def store_existing_file(
    session_id: str,
    src: Path,
    *,
    original_filename: str,
    source_type: str,
    source_url: str | None = None,
) -> dict:
    suffix = src.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        src.unlink(missing_ok=True)
        raise HTTPException(status_code=415, detail="Unsupported recording format.")
    return sessions.update_session(
        session_id,
        status="uploaded",
        stage="uploading",
        completed_stages=["uploading"],
        upload_name=original_filename,
        original_filename=original_filename,
        upload_bytes=src.stat().st_size,
        source_type=source_type,
        source_url=source_url,
        error=None,
    )


async def _write_limited(upload: UploadFile, dest: Path, *, empty_ok: bool = False) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    limit = max_upload_bytes()
    size = 0
    try:
        with dest.open("wb") as handle:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    handle.close()
                    dest.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail="Recording exceeds the upload size limit.")
                handle.write(chunk)
    finally:
        await upload.close()
    if size <= 0:
        dest.unlink(missing_ok=True)
        if empty_ok:
            return dest
        raise HTTPException(status_code=400, detail="The uploaded recording is empty.")
    return dest
