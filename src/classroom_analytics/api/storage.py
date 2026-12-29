"""Private media storage. Local disk is the default. Supabase Storage is optional."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

BUCKETS = {
    "audio": "interactiq-audio",
    "video": "interactiq-video",
    "reports": "interactiq-reports",
}


def supabase_secret_key() -> str:
    return (
        os.environ.get("SUPABASE_SECRET_KEY", "").strip()
        or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    )


def supabase_configured() -> bool:
    return bool(os.environ.get("SUPABASE_URL", "").strip() and supabase_secret_key())


def storage_status() -> dict[str, Any]:
    return {
        "backend": "supabase" if supabase_configured() else "local_private",
        "supabase_configured": supabase_configured(),
        "public_media_urls": False,
    }


def storage_health() -> dict[str, Any]:
    status = storage_status()
    if not supabase_configured():
        status["ready"] = True
        return status
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = supabase_secret_key()
    try:
        response = httpx.get(
            f"{base}/storage/v1/bucket",
            headers={"Authorization": f"Bearer {key}", "apikey": key},
            timeout=15.0,
        )
        status["ready"] = response.status_code < 300
        if response.status_code >= 300:
            status["error"] = f"Storage probe failed with status {response.status_code}."
    except Exception as exc:  # noqa: BLE001
        status["ready"] = False
        status["error"] = str(exc)[:160]
    return status


def upload_private_file(kind: str, object_key: str, path: Path, content_type: str) -> dict[str, Any]:
    """Upload a private object when Supabase is configured. Never returns a public URL."""
    if not path.is_file():
        return {"uploaded": False, "reason": "missing_file"}
    if not supabase_configured():
        return {
            "uploaded": False,
            "backend": "local_private",
            "object_key": object_key,
            "reason": "Supabase Storage is not configured. The file remains on private local disk.",
        }
    bucket = BUCKETS[kind]
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = supabase_secret_key()
    url = f"{base}/storage/v1/object/{bucket}/{object_key}"
    headers = {
        "Authorization": f"Bearer {key}",
        "apikey": key,
        "Content-Type": content_type,
        "x-upsert": "true",
    }
    with path.open("rb") as handle:
        response = httpx.post(url, headers=headers, content=handle.read(), timeout=60.0)
    if response.status_code >= 300:
        return {
            "uploaded": False,
            "backend": "supabase",
            "object_key": object_key,
            "reason": f"Supabase Storage upload failed with status {response.status_code}.",
        }
    return {
        "uploaded": True,
        "backend": "supabase",
        "bucket": bucket,
        "object_key": object_key,
        "public_url": None,
    }


def delete_private_object(kind: str, object_key: str) -> dict[str, Any]:
    """Delete one private object. Missing configuration is a no-op."""
    if not object_key:
        return {"deleted": False, "reason": "missing_key"}
    if not supabase_configured():
        return {"deleted": False, "reason": "local_private"}
    bucket = BUCKETS[kind]
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = supabase_secret_key()
    url = f"{base}/storage/v1/object/{bucket}/{object_key}"
    headers = {"Authorization": f"Bearer {key}", "apikey": key}
    outcome: dict[str, Any] = {"deleted": False, "missing": False, "status": None, "bucket": bucket, "object_key": object_key}
    try:
        response = httpx.delete(url, headers=headers, timeout=30.0)
    except httpx.HTTPError as exc:
        outcome["error"] = type(exc).__name__
        return outcome
    outcome["status"] = response.status_code
    outcome["deleted"] = response.status_code < 300
    outcome["missing"] = _object_is_missing(response)
    return outcome


def _object_is_missing(response: httpx.Response) -> bool:
    """Supabase Storage reports a missing object as HTTP 400 with an embedded 404."""
    if response.status_code == 404:
        return True
    if response.status_code != 400:
        return False
    try:
        body = response.json()
    except ValueError:
        return False
    return isinstance(body, dict) and (str(body.get("statusCode")) == "404" or body.get("error") == "not_found")


def delete_session_objects(session_id: str, doc: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Best-effort cleanup of private media and report objects for one session."""
    doc = doc or {}
    if doc.get("storage_backend") == "supabase" and not supabase_configured():
        # The recording was uploaded, but the settings needed to remove it are missing.
        return [{"deleted": False, "missing": False, "status": None, "error": "storage_not_configured", "object_key": session_id}]
    targets = [
        ("audio", str(doc.get("audio_object_key") or f"{session_id}/class_16k_mono.wav")),
        ("reports", f"{session_id}/result_reviewed.json"),
        ("reports", f"{session_id}/report.pdf"),
    ]
    video_key = doc.get("video_object_key")
    if video_key:
        targets.append(("video", str(video_key)))
    return [delete_private_object(kind, key) for kind, key in targets]


def failed_deletions(outcomes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Outcomes where a private object may still exist."""
    settled = {"local_private", "missing_key"}
    return [
        row
        for row in outcomes
        if not row.get("deleted") and not row.get("missing") and row.get("reason") not in settled
    ]


def signed_url(kind: str, object_key: str, expires_s: int = 120) -> str | None:
    """Create a short-lived signed URL. Callers must not log the URL."""
    if not supabase_configured():
        return None
    bucket = BUCKETS[kind]
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = supabase_secret_key()
    url = f"{base}/storage/v1/object/sign/{bucket}/{object_key}"
    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {key}", "apikey": key, "Content-Type": "application/json"},
        json={"expiresIn": expires_s},
        timeout=20.0,
    )
    if response.status_code >= 300:
        return None
    payload = response.json()
    signed = payload.get("signedURL") or payload.get("signedUrl")
    if not signed:
        return None
    if str(signed).startswith("http"):
        return str(signed)
    return f"{base}/storage/v1{signed}"
