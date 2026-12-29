"""Account approval, invitations, and the activity log.

PostgreSQL gets these tables from ``db/migrations/006_platform.sql``.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, Uuid, delete, func, select
from sqlalchemy.orm import Mapped, mapped_column

from classroom_analytics.api.db import Base, ClassroomRow, ProfileRow, _now, read_session
from classroom_analytics.api.learning_db import SchoolRow, _doc, new_id, open_session

log = logging.getLogger("interactiq.api")


class AccountRequestRow(Base):
    __tablename__ = "account_requests"
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)


class InvitationRow(Base):
    __tablename__ = "invitations"
    invitation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(200), index=True)
    scope_type: Mapped[str] = mapped_column(String(16))
    scope_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    invited_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ActivityRow(Base):
    __tablename__ = "activity_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    classroom_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


# --- approval


def ask_for_approval(user_id: str) -> None:
    with open_session() as s:
        if s.get(AccountRequestRow, user_id) is None:
            s.add(AccountRequestRow(user_id=user_id))
            s.commit()


def is_waiting(user_id: str) -> bool:
    with read_session() as s:
        row = s.get(AccountRequestRow, user_id)
        return row is not None and row.decided_at is None


def close_request(user_id: str, decided_by: str | None) -> None:
    with open_session() as s:
        row = s.get(AccountRequestRow, user_id)
        if row is not None and row.decided_at is None:
            row.decided_at, row.decided_by = _now(), decided_by
            s.commit()


def waiting_accounts() -> set[str]:
    with read_session() as s:
        return set(s.scalars(select(AccountRequestRow.user_id).where(AccountRequestRow.decided_at.is_(None))))


# --- invitations


def invite(email: str, scope_type: str, scope_id: str, role: str, invited_by: str | None) -> None:
    """Record an invitation. A newer one for the same person and place replaces the old one."""
    email = email.strip().lower()
    with open_session() as s:
        for row in s.scalars(
            select(InvitationRow).where(
                InvitationRow.email == email, InvitationRow.scope_type == scope_type,
                InvitationRow.scope_id == scope_id, InvitationRow.status == "pending",
            )
        ):
            row.status, row.answered_at = "cancelled", _now()
        s.add(InvitationRow(invitation_id=new_id(), email=email, scope_type=scope_type, scope_id=scope_id, role=role, invited_by=invited_by))
        s.commit()


def pending_for(email: str | None) -> list[dict[str, Any]]:
    """What a signed-in person has been invited to, with who asked."""
    if not email:
        return []
    with read_session() as s:
        rows = s.execute(
            select(InvitationRow, ProfileRow.display_name, ProfileRow.email)
            .join(ProfileRow, ProfileRow.user_id == InvitationRow.invited_by, isouter=True)
            .where(InvitationRow.email == email.strip().lower(), InvitationRow.status == "pending")
            .order_by(InvitationRow.created_at)
        ).all()
        out = []
        for row, inviter, inviter_email in rows:
            place = s.get(ClassroomRow, row.scope_id) if row.scope_type == "classroom" else s.get(SchoolRow, row.scope_id)
            if place is not None:
                out.append({**_doc(row, "invited_by"), "place": place.name, "invited_by_name": inviter, "invited_by_email": inviter_email})
        return out


def pending_in(scope_type: str, scope_id: str) -> list[dict[str, Any]]:
    with read_session() as s:
        rows = s.scalars(
            select(InvitationRow)
            .where(InvitationRow.scope_type == scope_type, InvitationRow.scope_id == scope_id, InvitationRow.status == "pending")
            .order_by(InvitationRow.created_at)
        )
        return [{k: v for k, v in _doc(row).items() if k in {"invitation_id", "email", "role", "created_at"}} for row in rows]


def get_invitation(invitation_id: str) -> dict[str, Any] | None:
    with read_session() as s:
        row = s.get(InvitationRow, invitation_id)
        return _doc(row) if row else None


def answer(invitation_id: str, status: str) -> None:
    with open_session() as s:
        row = s.get(InvitationRow, invitation_id)
        if row is not None and row.status == "pending":
            row.status, row.answered_at = status, _now()
            s.commit()


def forget_scope(scope_type: str, scope_id: str) -> None:
    with open_session() as s:
        s.execute(delete(InvitationRow).where(InvitationRow.scope_type == scope_type, InvitationRow.scope_id == scope_id))
        s.commit()


# --- activity log


def record(user: dict[str, Any], action: str, object_type: str, object_id: str | None, classroom_id: str | None = None) -> None:
    """Note a sensitive action by id only. A failure here must not undo the action itself."""
    try:
        with open_session() as s:
            s.add(ActivityRow(user_id=user.get("user_id"), action=action, object_type=object_type, object_id=object_id, classroom_id=classroom_id))
            s.commit()
    except Exception as exc:  # noqa: BLE001
        log.warning("activity was not recorded: %s %s (%s)", action, object_type, type(exc).__name__)


def recent_activity(limit: int = 100) -> list[dict[str, Any]]:
    with read_session() as s:
        rows = s.execute(
            select(ActivityRow, ProfileRow.email)
            .join(ProfileRow, ProfileRow.user_id == ActivityRow.user_id, isouter=True)
            .order_by(ActivityRow.id.desc())
            .limit(limit)
        )
        return [{**_doc(row), "email": email} for row, email in rows]


def count_admins() -> int:
    with read_session() as s:
        return int(s.scalar(select(func.count()).select_from(ProfileRow).where(ProfileRow.role == "admin")) or 0)
