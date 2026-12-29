"""Invitations and the administrator's view of the site."""

from __future__ import annotations

import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from classroom_analytics import __version__
from classroom_analytics.api import accounts_db, classrooms, llm, sessions
from classroom_analytics.api import learning_db as store
from classroom_analytics.api.access import can_manage_users, current_user
from classroom_analytics.api.db import database_status, update_profile_role
from classroom_analytics.api.settings import asr_model, data_dir, google_client_id, public_base_url, video_analysis_enabled
from classroom_analytics.api.storage import storage_health

router = APIRouter(prefix="/api")
GB = 1024**3


@router.get("/invitations")
def my_invitations() -> dict:
    return {"invitations": accounts_db.pending_for(current_user().get("email"))}


def _my_invitation(invitation_id: str) -> dict[str, Any]:
    email = str(current_user().get("email") or "").strip().lower()
    row = accounts_db.get_invitation(invitation_id)
    if row is None or not email or row["email"] != email or row["status"] != "pending":
        raise HTTPException(status_code=404, detail="This invitation is no longer open.")
    return row


@router.post("/invitations/{invitation_id}/accept")
def accept_invitation(invitation_id: str) -> dict:
    row = _my_invitation(invitation_id)
    user = current_user()
    if user["role"] == "student" and not user.get("pending"):
        raise HTTPException(status_code=403, detail="Your account type cannot join a classroom or school. Ask an InteractIQ admin.")
    try:
        if row["scope_type"] == "classroom":
            classrooms.set_member(row["scope_id"], user["user_id"], row["role"])
        else:
            store.set_school_member(row["scope_id"], user["user_id"], row["role"])
    except FileNotFoundError as exc:
        accounts_db.answer(invitation_id, "cancelled")
        raise HTTPException(status_code=404, detail="That classroom no longer exists.") from exc
    if user.get("pending"):
        # Someone already approved on this site vouched for this person.
        update_profile_role(user["user_id"], "reviewer" if row["role"] == "reviewer" else "teacher")
        accounts_db.close_request(user["user_id"], row["invited_by"])
    accounts_db.answer(invitation_id, "accepted")
    accounts_db.record(user, "accept_invitation", row["scope_type"], row["scope_id"], row["scope_id"] if row["scope_type"] == "classroom" else None)
    return {"accepted": True, "scope_type": row["scope_type"], "scope_id": row["scope_id"]}


@router.post("/invitations/{invitation_id}/decline")
def decline_invitation(invitation_id: str) -> dict:
    _my_invitation(invitation_id)
    accounts_db.answer(invitation_id, "declined")
    return {"declined": True}


# --- administrator


def _require_admin() -> None:
    if not can_manage_users():
        raise HTTPException(status_code=403, detail="Only an admin can see this.")


def _memory() -> dict[str, float] | None:
    try:
        rows = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines())
        return {name: round(int(rows[key].split()[0]) / 1024**2, 1) for name, key in (("total_gb", "MemTotal"), ("available_gb", "MemAvailable"))}
    except (OSError, KeyError, ValueError):
        return None


@router.get("/admin/status")
def admin_status() -> dict:
    """Everything an administrator needs to see whether the site is healthy."""
    _require_admin()
    folder = data_dir()
    while not folder.exists():
        folder = folder.parent
    disk = shutil.disk_usage(folder)
    rows = sessions.list_sessions()
    failed = [r for r in rows if r["status"] == "failed"]
    return {
        "version": __version__,
        "device": "cpu",
        "public_base_url": public_base_url(),
        "asr_model": asr_model(),
        "database": database_status(),
        "storage": storage_health(),
        "ai": llm.status(),
        "video_analysis": video_analysis_enabled(),
        "google_drive_configured": bool(google_client_id()),
        "disk": {"free_gb": round(disk.free / GB, 1), "total_gb": round(disk.total / GB, 1)},
        "memory": _memory(),
        "sessions": dict(Counter(str(r["status"]) for r in rows)),
        "failed_sessions": [{k: r[k] for k in ("session_id", "title", "error", "updated_at")} for r in failed[:20]],
        "accounts_waiting": len(accounts_db.waiting_accounts()),
    }


@router.get("/admin/activity")
def admin_activity(limit: int = Query(default=100, ge=1, le=500)) -> dict:
    _require_admin()
    return {"activity": accounts_db.recent_activity(limit)}


@router.get("/admin/usage")
def admin_usage() -> dict:
    """Recorded and analysed hours by month and by school. Counted from the sessions themselves."""
    _require_admin()
    school_of: dict[str, str] = {}
    names: dict[str, str] = {}
    for school in store.list_schools(None, everything=True):
        names[school["school_id"]] = school["name"]
        for classroom_id in store.school_classroom_ids(school["school_id"]):
            school_of[classroom_id] = school["school_id"]
    totals: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: {"recordings": 0, "hours": 0.0, "processing_hours": 0.0})
    for row in sessions.list_sessions():
        if row["status"] != "completed" or row["reanalysis_of"]:
            continue
        cell = totals[(str(row["created_at"] or "")[:7], names.get(school_of.get(str(row["classroom_id"]), ""), "No school"))]
        cell["recordings"] += 1
        cell["hours"] += float(row["duration_s"] or 0) / 3600
        cell["processing_hours"] += float(row["processing_duration_s"] or 0) / 3600
    return {
        "usage": [
            {"month": month, "school": school, **{k: round(v, 2) for k, v in cell.items()}}
            for (month, school), cell in sorted(totals.items(), reverse=True)
        ],
        "note": "Deleted sessions are not counted.",
    }
