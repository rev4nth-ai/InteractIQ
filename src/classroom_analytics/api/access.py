"""Classroom-level authorization. Frontend route guards are not sufficient."""

from __future__ import annotations

import os
from contextvars import ContextVar
from typing import Any

from fastapi import HTTPException

_CURRENT: ContextVar[dict[str, Any] | None] = ContextVar("interactiq_user", default=None)

ROLE_PERMISSIONS = {
    "admin": {"manage_users", "manage_classrooms", "view_all", "configure"},
    "teacher": {"manage_own_classrooms", "start_sessions", "upload", "view_own", "correct_speakers", "download_reports"},
    "reviewer": {"review_assigned", "correct_speakers", "download_reports"},
    "student": {"view_permitted"},
}


def set_current_user(user: dict[str, Any] | None) -> None:
    _CURRENT.set(user)


def current_user() -> dict[str, Any]:
    user = _CURRENT.get()
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def signup_mode() -> str:
    """``approval`` (default) makes new accounts wait. ``open`` makes them teachers at once."""
    return "open" if os.environ.get("INTERACTIQ_SIGNUP", "").strip().lower() == "open" else "approval"


def ensure_profile(identity: dict[str, Any]) -> dict[str, Any]:
    """
    The local profile for a signed-in person, created on first use.

    Nobody becomes an administrator by being first. Whoever runs the server names one in
    ``INTERACTIQ_ADMIN_EMAIL``; that confirmed address is an administrator, also if the
    account already exists. A waiting account has the role ``student``, which can open nothing.
    """
    from classroom_analytics.api import accounts_db
    from classroom_analytics.api.db import get_profile, update_profile_role, upsert_profile

    user_id = str(identity.get("user_id") or "")
    email = identity.get("email")
    user = identity.get("user") or {}
    named = os.environ.get("INTERACTIQ_ADMIN_EMAIL", "").strip().lower()
    confirmed = bool(user.get("email_confirmed_at") or user.get("confirmed_at"))
    is_named_admin = bool(named) and confirmed and str(email or "").strip().lower() == named
    existing = get_profile(user_id)
    if existing:
        if is_named_admin and existing["role"] != "admin":
            update_profile_role(user_id, "admin")
            accounts_db.close_request(user_id, None)
            accounts_db.record({"user_id": user_id}, "named_admin", "account", user_id)
            existing["role"] = "admin"
        existing["pending"] = existing["role"] == "student" and accounts_db.is_waiting(user_id)
        return existing
    if is_named_admin:
        role = "admin"
    else:
        role = "teacher" if signup_mode() == "open" else "student"
    profile = {
        "user_id": user_id,
        "email": email,
        "display_name": (user.get("user_metadata") or {}).get("display_name") or email,
        "role": role,
    }
    upsert_profile(profile)
    if role == "student":
        accounts_db.ask_for_approval(user_id)
    return {**profile, "pending": role == "student"}


def can_manage_users(user: dict[str, Any] | None = None) -> bool:
    user = user or current_user()
    return user.get("role") == "admin" or bool(user.get("auth_disabled"))


def _is_admin(user: dict[str, Any]) -> bool:
    return bool(user.get("auth_disabled")) or user.get("role") == "admin"


def can_access_classroom(classroom: dict[str, Any], user: dict[str, Any] | None = None) -> bool:
    """May open the classroom and read what is in it."""
    user = user or current_user()
    if _is_admin(user):
        return True
    if user.get("role") not in {"teacher", "reviewer"} or not user.get("user_id"):
        return False
    if classroom.get("owner_user_id") == user["user_id"]:
        return True
    return any(
        member.get("user_id") == user["user_id"] and member.get("role") in {"teacher", "reviewer", "admin"}
        for member in classroom.get("members") or []
    )


def can_edit_classroom(classroom: dict[str, Any], user: dict[str, Any] | None = None) -> bool:
    """May change the classroom. A person invited to view it may not."""
    user = user or current_user()
    if _is_admin(user):
        return True
    if user.get("role") != "teacher" or not user.get("user_id"):
        return False
    if classroom.get("owner_user_id") == user["user_id"]:
        return True
    return any(
        member.get("user_id") == user["user_id"] and member.get("role") in {"teacher", "admin"}
        for member in classroom.get("members") or []
    )


def _session_classroom(doc: dict[str, Any], known: dict[str, dict[str, Any]] | None) -> dict[str, Any] | None:
    classroom_id = str(doc.get("classroom_id") or "")
    if not classroom_id:
        return None
    if known is not None:
        return known.get(classroom_id)
    from classroom_analytics.api import classrooms

    try:
        return classrooms.get_classroom(classroom_id)
    except FileNotFoundError:
        return None


def can_access_session(
    doc: dict[str, Any], user: dict[str, Any] | None = None, *, known: dict[str, dict[str, Any]] | None = None
) -> bool:
    """May read a session. ``known`` maps classroom ids to classrooms when many are checked."""
    user = user or current_user()
    if _is_admin(user):
        return True
    if user.get("role") not in {"teacher", "reviewer"} or not user.get("user_id"):
        return False
    if doc.get("owner_user_id") == user["user_id"]:
        return True
    # Sessions from before accounts existed have no owner. Only admins may open them.
    classroom = _session_classroom(doc, known)
    return classroom is not None and can_access_classroom(classroom, user)


def can_edit_session(doc: dict[str, Any], user: dict[str, Any] | None = None) -> bool:
    """May replace, analyse, or delete a recording."""
    user = user or current_user()
    if _is_admin(user):
        return True
    if user.get("role") != "teacher" or not user.get("user_id"):
        return False
    if doc.get("owner_user_id") == user["user_id"]:
        return True
    classroom = _session_classroom(doc, None)
    return classroom is not None and can_edit_classroom(classroom, user)


def require_session_access(doc: dict[str, Any], *, edit: bool = False) -> None:
    if not can_access_session(doc):
        raise HTTPException(status_code=403, detail="You do not have access to this session.")
    if edit and not can_edit_session(doc):
        raise HTTPException(status_code=403, detail="You can view this session but not change it.")


def require_roles(*roles: str) -> dict[str, Any]:
    user = current_user()
    if user.get("auth_disabled") or user.get("role") in roles or user.get("role") == "admin":
        return user
    raise HTTPException(status_code=403, detail="You do not have permission for this action.")


def session_or_404(session_id: str, *, edit: bool = False) -> dict[str, Any]:
    """The session, after checking that the signed-in person may read or change it."""
    from classroom_analytics.api import sessions

    try:
        doc = sessions.read_session(session_id)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Session not found.") from exc
    require_session_access(doc, edit=edit)
    return doc
