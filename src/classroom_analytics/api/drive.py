"""Authorized Google Drive download. Tokens are used once and never logged."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from classroom_analytics.api.settings import ALLOWED_SUFFIXES, max_upload_bytes
from classroom_analytics.api.sources import parse_drive_url

MIME_SUFFIX = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/ogg": ".ogg",
    "audio/flac": ".flac",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
}

DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"


class DriveAccessError(ValueError):
    """Raised when Drive authorization or download fails."""


def inspect_drive_url(url: str) -> dict[str, Any]:
    parsed = parse_drive_url(url)
    return {
        **parsed,
        "authorization_required": True,
        "public_download_assumed": False,
        "message": (
            "Authorize Google Drive access for this file. InteractIQ does not assume "
            "that a pasted Drive link is publicly downloadable."
        ),
    }


def download_drive_file(
    *,
    file_id: str,
    access_token: str,
    dest_dir: Path,
) -> dict[str, Any]:
    token = (access_token or "").strip()
    if not token:
        raise DriveAccessError("Google Drive authorization is required.")
    if not file_id:
        raise DriveAccessError("A Google Drive file id is required.")

    meta = _drive_json(
        f"{DRIVE_FILES}/{urllib.parse.quote(file_id)}?fields=id,name,mimeType,size,capabilities/canDownload",
        token,
    )
    if meta.get("capabilities", {}).get("canDownload") is False:
        raise DriveAccessError("This Google Drive file cannot be downloaded with the granted access.")
    size = int(meta.get("size") or 0)
    if size and size > max_upload_bytes():
        raise DriveAccessError("The Google Drive file exceeds the upload size limit.")

    name = Path(str(meta.get("name") or f"{file_id}.bin")).name
    suffix = Path(name).suffix.lower()
    mime = str(meta.get("mimeType") or "").split(";")[0].strip().lower()
    if suffix not in ALLOWED_SUFFIXES:
        suffix = MIME_SUFFIX.get(mime, suffix or ".bin")
    if suffix not in ALLOWED_SUFFIXES:
        raise DriveAccessError("The Google Drive file is not a supported audio or video format.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"recording{suffix}"
    _drive_download(
        f"{DRIVE_FILES}/{urllib.parse.quote(file_id)}?alt=media",
        token,
        dest,
    )
    return {
        "path": dest,
        "filename": name,
        "mime_type": meta.get("mimeType"),
        "bytes": dest.stat().st_size,
        "file_id": file_id,
    }


def _drive_json(url: str, token: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise DriveAccessError("Google Drive access was denied or the authorization expired.") from exc
        if exc.code == 404:
            raise DriveAccessError("The Google Drive file was not found or is not shared with this account.") from exc
        raise DriveAccessError(f"Google Drive metadata request failed with status {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise DriveAccessError("Google Drive could not be reached.") from exc


def _drive_download(url: str, token: str, dest: Path) -> None:
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    limit = max_upload_bytes()
    written = 0
    try:
        with urllib.request.urlopen(request, timeout=120) as response, dest.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > limit:
                    handle.close()
                    dest.unlink(missing_ok=True)
                    raise DriveAccessError("The Google Drive file exceeds the upload size limit.")
                handle.write(chunk)
    except DriveAccessError:
        raise
    except urllib.error.HTTPError as exc:
        dest.unlink(missing_ok=True)
        if exc.code in {401, 403}:
            raise DriveAccessError("Google Drive access was denied or the authorization expired.") from exc
        raise DriveAccessError(f"Google Drive download failed with status {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        dest.unlink(missing_ok=True)
        raise DriveAccessError("Google Drive download could not complete.") from exc
    if written <= 0:
        dest.unlink(missing_ok=True)
        raise DriveAccessError("The Google Drive file was empty.")
