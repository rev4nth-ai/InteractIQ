"""Classroom, learning, material, AI, and school endpoints.

Every route resolves the classroom first and checks access before touching data.
Reviewers can read a classroom. Only its teachers and platform admins can change it.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from classroom_analytics.api import accounts_db, classrooms, insights, llm, materials, sessions
from classroom_analytics.api import learning_db as store
from classroom_analytics.api.access import _is_admin, can_access_classroom, can_edit_classroom, current_user, require_session_access
from classroom_analytics.api.db import upsert_classroom
from classroom_analytics.api.ingest import ensure_space
from classroom_analytics.api.protection import limit_user
from classroom_analytics.api.report_loader import load_report_result, load_session_summary
from classroom_analytics.api.settings import data_dir
from classroom_analytics.pipeline import learning, teacher_insights

router = APIRouter(prefix="/api")
log = logging.getLogger("interactiq.api")
MAX_TREND_SESSIONS = 30
MIN_GROUP = 5  # an average over fewer students says too much about each of them


def _classroom(classroom_id: str, *, edit: bool = False) -> dict[str, Any]:
    try:
        doc = classrooms.get_classroom(classroom_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Classroom not found.") from exc
    user = current_user()
    if not can_access_classroom(doc, user):
        raise HTTPException(status_code=403, detail="You do not have access to this classroom.")
    if edit and not can_edit_classroom(doc, user):
        raise HTTPException(status_code=403, detail="Only a teacher of this classroom can change it.")
    if edit:
        upsert_classroom(doc)  # the related tables reference the database copy
    return doc


def _user_id() -> str | None:
    return current_user().get("user_id")


# --- classroom overview


class MemberBody(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    role: Literal["teacher", "reviewer"] = "reviewer"


def _session_summaries(classroom_id: str) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], int]:
    """Every analysed class, newest first, and how many could not be read. Repeated analyses count once."""
    out, unreadable = [], 0
    for row in sessions.list_sessions():
        if row.get("classroom_id") != classroom_id or row.get("status") != "completed" or row.get("reanalysis_of"):
            continue
        try:
            out.append((row, load_session_summary(row)))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("session %s was left out of the classroom page: %s", row["session_id"], type(exc).__name__)
            unreadable += 1
    return out, unreadable


@router.get("/classrooms/{classroom_id}")
def classroom_detail(classroom_id: str) -> dict:
    doc = _classroom(classroom_id)
    return {**doc, "can_edit": can_edit_classroom(doc), "ai": llm.status()}


@router.delete("/classrooms/{classroom_id}")
def remove_classroom(classroom_id: str) -> dict:
    """Only the owner or a platform admin. Recordings are deleted first, one by one, on purpose."""
    doc = _classroom(classroom_id, edit=True)
    user = current_user()
    if not _is_admin(user) and doc.get("owner_user_id") != user.get("user_id"):
        raise HTTPException(status_code=403, detail="Only the classroom owner can delete it.")
    if store.has_sessions(classroom_id) or any(s.get("classroom_id") == classroom_id for s in sessions.list_sessions()):
        raise HTTPException(status_code=409, detail="Delete this classroom's sessions first, so their recordings are removed too.")
    store.delete_classroom_data(classroom_id)
    accounts_db.forget_scope("classroom", classroom_id)
    classrooms.forget(classroom_id)
    accounts_db.record(user, "delete_classroom", "classroom", classroom_id, classroom_id)
    return {"deleted": True}


@router.get("/classrooms/{classroom_id}/insights")
def classroom_insights(classroom_id: str) -> dict:
    _classroom(classroom_id)
    found, unreadable = _session_summaries(classroom_id)
    overview = learning.class_overview(store.list_students(classroom_id), *store.assessment_data(classroom_id))
    points = [summary["point"] for _, summary in found[:MAX_TREND_SESSIONS]]
    # The trend shows recent classes. What was ever taught needs all of them.
    segments = [{"session_id": row["session_id"], "segments": summary["segments"]} for row, summary in found]
    return {
        "teaching": teacher_insights.summarize(points, overview),
        "learning": overview,
        "evidence": learning.taught_and_understood(overview, segments),
        "sessions_analysed": len(found),
        "sessions_unreadable": unreadable,
    }


# --- members


@router.get("/classrooms/{classroom_id}/members")
def classroom_members(classroom_id: str) -> dict:
    from classroom_analytics.api.db import get_profile

    doc = _classroom(classroom_id)
    rows = []
    for member in doc.get("members") or []:
        profile = (get_profile(str(member.get("user_id"))) if member.get("user_id") else None) or {}
        rows.append({**member, "email": profile.get("email"), "display_name": profile.get("display_name")})
    invited = accounts_db.pending_in("classroom", classroom_id) if can_edit_classroom(doc) else []
    return {"members": rows, "invitations": invited}


def _member_with_email(user_ids: set[str], email: str) -> str | None:
    profile = store.find_profile_by_email(email)
    return profile["user_id"] if profile and profile["user_id"] in user_ids else None


@router.post("/classrooms/{classroom_id}/members")
def add_classroom_member(classroom_id: str, body: MemberBody) -> dict:
    """
    Invite someone, or change the role of someone who already joined.

    An invited person must accept. The answer is the same whether or not the address has
    an account, so this cannot be used to find out who uses InteractIQ.
    """
    doc = _classroom(classroom_id, edit=True)
    member = _member_with_email({str(m.get("user_id")) for m in doc.get("members") or []}, body.email)
    if member and member == doc.get("owner_user_id"):
        raise HTTPException(status_code=400, detail="The classroom owner's role cannot be changed.")
    if member:
        classrooms.set_member(classroom_id, member, body.role)
        accounts_db.record(current_user(), f"member_{body.role}", "account", member, classroom_id)
    else:
        limit_user(current_user(), "invite", 60)
        accounts_db.invite(body.email, "classroom", classroom_id, body.role, _user_id())
    return classroom_members(classroom_id)


@router.delete("/classrooms/{classroom_id}/invitations/{invitation_id}")
def cancel_classroom_invitation(classroom_id: str, invitation_id: str) -> dict:
    _classroom(classroom_id, edit=True)
    _cancel_invitation("classroom", classroom_id, invitation_id)
    return classroom_members(classroom_id)


def _cancel_invitation(scope_type: str, scope_id: str, invitation_id: str) -> None:
    row = accounts_db.get_invitation(invitation_id)
    if row is None or (row["scope_type"], row["scope_id"]) != (scope_type, scope_id):
        raise HTTPException(status_code=404, detail="Invitation not found.")
    accounts_db.answer(invitation_id, "cancelled")


@router.delete("/classrooms/{classroom_id}/members/{user_id}")
def remove_classroom_member(classroom_id: str, user_id: str) -> dict:
    doc = _classroom(classroom_id, edit=True)
    if user_id == doc.get("owner_user_id"):
        raise HTTPException(status_code=400, detail="The classroom owner cannot be removed.")
    classrooms.set_member(classroom_id, user_id, None)
    accounts_db.record(current_user(), "remove_member", "account", user_id, classroom_id)
    if user_id == _user_id() and not _is_admin(current_user()):
        return {"members": [], "invitations": []}  # they just left
    return classroom_members(classroom_id)


# --- students (their marks are in assessment_routes)


def _student(student_id: str, *, edit: bool = False) -> dict[str, Any]:
    row = store.get_student(student_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Student not found.")
    _classroom(row["classroom_id"], edit=edit)
    return row


# --- materials


@router.get("/classrooms/{classroom_id}/materials")
def get_materials(classroom_id: str) -> dict:
    _classroom(classroom_id)
    return {"materials": store.list_materials(classroom_id)}


def _ready_for_material(classroom_id: str) -> None:
    _classroom(classroom_id, edit=True)
    limit_user(current_user(), "material", 60)
    ensure_space(data_dir())


@router.post("/classrooms/{classroom_id}/materials")
async def post_material(classroom_id: str, request: Request) -> dict:
    """Multipart form: ``file`` is the document, ``title`` an optional name."""
    await run_in_threadpool(_ready_for_material, classroom_id)  # before the body is read
    async with request.form(max_files=1, max_fields=2) as form:
        file, title = form.get("file"), str(form.get("title") or "")[:160]
        if not isinstance(file, UploadFile):
            raise HTTPException(status_code=422, detail="Attach a document.")
        data = await file.read(materials.MAX_BYTES + 1)
    if len(data) > materials.MAX_BYTES:
        raise HTTPException(status_code=413, detail="The document is larger than 25 MB.")
    filename = (file.filename or "document").replace("\\", "/").rsplit("/", 1)[-1][:260]
    try:
        doc = await run_in_threadpool(materials.extract_safely, filename, data)
    except materials.MaterialError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record = {"title": title.strip() or filename.rsplit(".", 1)[0][:160], "filename": filename, "kind": doc["kind"], "outline": doc["outline"]}
    saved = await run_in_threadpool(store.save_material, classroom_id, record, materials.chunk(doc["pages"]), _user_id())
    insights.embed_material(saved["material_id"], classroom_id)
    return saved


@router.get("/classrooms/{classroom_id}/materials/search")
def search_materials(classroom_id: str, q: str = Query(min_length=2, max_length=300)) -> dict:
    _classroom(classroom_id)
    # Word search only: it answers at once and never waits for a running analysis.
    return {"results": materials.rank(q, store.material_chunks(classroom_id), None, limit=6)}


@router.delete("/materials/{material_id}")
def remove_material(material_id: str) -> dict:
    row = store.get_material(material_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Material not found.")
    _classroom(row["classroom_id"], edit=True)
    store.delete_material(material_id)
    accounts_db.record(current_user(), "delete_material", "material", material_id, row["classroom_id"])
    return {"deleted": True}


# --- AI


class InsightBody(BaseModel):
    kind: Literal[
        "lesson_summary", "teacher_recommendations", "quiz", "ask_materials",
        "lesson_outline", "topic_gap", "revision_plan", "progress_narrative",
    ]
    scope_type: Literal["session", "classroom", "student"]
    scope_id: str = Field(min_length=1, max_length=64)
    question: str | None = Field(default=None, max_length=300)
    topic: str | None = Field(default=None, max_length=120)
    count: int = Field(default=3, ge=1, le=5)


SCOPES = {
    "lesson_summary": "session", "teacher_recommendations": "session",
    "quiz": "classroom", "ask_materials": "classroom", "lesson_outline": "classroom", "topic_gap": "classroom",
    "revision_plan": "student", "progress_narrative": "student",
}


def _scope(scope_type: str, scope_id: str, *, edit: bool = False) -> str | None:
    """Check access to an insight's subject. Returns its classroom id."""
    if scope_type == "session":
        try:
            doc = sessions.read_session(scope_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="Session not found.") from exc
        require_session_access(doc, edit=edit)
        return doc.get("classroom_id")
    if scope_type == "student":
        return _student(scope_id, edit=edit)["classroom_id"]
    return _classroom(scope_id, edit=edit)["classroom_id"]


@router.get("/ai/status")
def ai_status() -> dict:
    current_user()
    return llm.status()


@router.post("/ai/insights", status_code=202)
def request_insight(body: InsightBody) -> dict:
    if SCOPES[body.kind] != body.scope_type:
        raise HTTPException(status_code=422, detail=f"This request works on a {SCOPES[body.kind]}.")
    classroom_id = _scope(body.scope_type, body.scope_id, edit=body.scope_type != "session")
    limit_user(current_user(), "ai", 60)
    if body.scope_type == "session" and sessions.read_session(body.scope_id).get("status") != "completed":
        raise HTTPException(status_code=409, detail="Wait for the analysis to finish.")
    if body.kind == "ask_materials" and not (body.question or "").strip():
        raise HTTPException(status_code=422, detail="Type a question.")
    if body.kind in {"quiz", "topic_gap", "lesson_outline"} and not (body.topic or "").strip():
        raise HTTPException(status_code=422, detail="Name a topic.")
    if body.kind in {"quiz", "ask_materials", "topic_gap", "lesson_outline"} and not store.list_materials(body.scope_id):
        raise HTTPException(status_code=409, detail="Upload teaching material for this classroom first.")
    variables = {"question": (body.question or "").strip(), "topic": (body.topic or "").strip(), "count": body.count}
    if classroom_id:
        try:
            upsert_classroom(classrooms.get_classroom(classroom_id))
        except FileNotFoundError:
            classroom_id = None
    try:
        return insights.start(
            body.kind,
            scope_type=body.scope_type,
            scope_id=body.scope_id,
            classroom_id=classroom_id,
            build=lambda: _evidence(body, classroom_id),
            variables=variables,
            user_id=_user_id(),
        )
    except llm.LlmError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _evidence(body: InsightBody, classroom_id: str | None) -> insights.Evidence:
    """Gather only what this request needs. Student names are left out on purpose."""
    if body.scope_type == "session":
        result = load_report_result(body.scope_id)
        if body.kind == "teacher_recommendations":
            point = teacher_insights.session_point(sessions.read_session(body.scope_id), result)
            found_points = teacher_insights.summarize([point])["suggestions"]
            return insights.Evidence(
                items=[{"id": f"A{i}", "action": s["action"], "reason": s["evidence"]} for i, s in enumerate(found_points, start=1)],
                note=None if found_points else "This session's numbers do not point to a specific change, so nothing was suggested.",
            )
        found, note = insights.transcript_sources(result)
        return insights.Evidence(sources=found, note=note or None)
    assert classroom_id
    if body.scope_type == "student":
        progress = learning.student_progress(body.scope_id, *store.assessment_data(classroom_id))
        if not progress["topics"]:
            return insights.Evidence()
        if body.kind == "progress_narrative":
            return insights.Evidence(items=learning.next_steps(progress))
        weakest = [t["topic"] for t in progress["topics"][:3]]
        facts = {"results": learning.in_words(progress), "topics": weakest}
        return insights.Evidence(facts=facts, sources=insights.topic_sources(classroom_id, weakest))
    query = (body.question or body.topic or "").strip()
    found_sources = insights.material_sources(classroom_id, query)
    if not found_sources:
        return insights.Evidence(note="Nothing in this classroom's materials fits. Use other words, or upload a document about it.")
    return insights.Evidence(sources=found_sources, note=insights.not_mentioned(query, found_sources))


@router.get("/ai/insights")
def get_insights(scope_type: Literal["session", "classroom", "student"], scope_id: str = Query(max_length=64)) -> dict:
    _scope(scope_type, scope_id)
    return {"insights": [insights.reconcile(row) for row in store.list_insights(scope_type, scope_id)]}


def _insight(insight_id: str) -> dict[str, Any]:
    row = store.get_insight(insight_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Insight not found.")
    _scope(row["scope_type"], row["scope_id"])
    return row


@router.get("/ai/insights/{insight_id}")
def get_insight(insight_id: str) -> dict:
    return insights.reconcile(_insight(insight_id))


@router.delete("/ai/insights/{insight_id}")
def remove_insight(insight_id: str) -> dict:
    row = _insight(insight_id)
    _scope(row["scope_type"], row["scope_id"], edit=True)
    store.delete_insight(insight_id)
    return {"deleted": True}


# --- schools: totals only, never transcripts or student names


class SchoolBody(BaseModel):
    name: str = Field(min_length=2, max_length=160)


class SchoolClassroomBody(BaseModel):
    classroom_id: str = Field(max_length=64)


class SchoolMemberBody(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    role: Literal["school_admin", "coordinator"] = "coordinator"


def _school(school_id: str, *, manage: bool = False) -> dict[str, Any]:
    user = current_user()
    found = next((s for s in store.list_schools(user.get("user_id"), everything=_is_admin(user)) if s["school_id"] == school_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="School not found.")
    if manage and found["my_role"] != "school_admin":
        raise HTTPException(status_code=403, detail="Only a school administrator can change this.")
    return found


@router.get("/schools")
def get_schools() -> dict:
    user = current_user()
    return {"schools": store.list_schools(user.get("user_id"), everything=_is_admin(user)), "can_create": _is_admin(user)}


@router.post("/schools")
def post_school(body: SchoolBody) -> dict:
    if not _is_admin(current_user()):
        raise HTTPException(status_code=403, detail="Only an InteractIQ admin can create a school.")
    return store.create_school(" ".join(body.name.split()), _user_id())


@router.get("/schools/{school_id}")
def school_overview(school_id: str) -> dict:
    school = _school(school_id)
    listed = sessions.list_sessions()
    rows = []
    for classroom_id in store.school_classroom_ids(school_id):
        try:
            doc = classrooms.get_classroom(classroom_id)
        except FileNotFoundError:
            continue
        own = [s for s in listed if s["classroom_id"] == classroom_id and s["status"] == "completed" and not s["reanalysis_of"]]
        overview = learning.class_overview(store.list_students(classroom_id), *store.assessment_data(classroom_id))
        latest = overview["assessments"][-1] if overview["assessments"] else None
        small = overview["students"] < MIN_GROUP
        if latest and small:
            latest = {**latest, "pct": None}
        rows.append(
            {
                "classroom_id": classroom_id,
                "name": doc.get("name"),
                "subject": doc.get("subject"),
                "teacher_name": doc.get("teacher_name"),
                "sessions_analysed": len(own),
                "last_session_at": max((str(s.get("created_at")) for s in own), default=None),
                "students": overview["students"],
                "assessments": len(overview["assessments"]),
                "latest_assessment": latest,
                "topics_to_revise": [] if small else overview["topics_to_revise"][:5],
                "small_group": small,
            }
        )
    rows.sort(key=lambda r: str(r["name"]).casefold())
    return {
        "school": school,
        "classrooms": rows,
        "members": store.school_members(school_id) if school["my_role"] == "school_admin" else [],
        "invitations": accounts_db.pending_in("school", school_id) if school["my_role"] == "school_admin" else [],
        "note": "Classrooms are listed by name, not ranked. Transcripts and student names stay with the classroom's teachers. "
        f"Results are hidden for classes with fewer than {MIN_GROUP} students.",
    }


@router.post("/schools/{school_id}/classrooms")
def add_school_classroom(school_id: str, body: SchoolClassroomBody) -> dict:
    _school(school_id, manage=True)
    _classroom(body.classroom_id, edit=True)
    if not store.link_classroom(school_id, body.classroom_id):
        raise HTTPException(status_code=409, detail="That classroom already belongs to another school. Remove it there first.")
    return school_overview(school_id)


@router.delete("/schools/{school_id}/classrooms/{classroom_id}")
def remove_school_classroom(school_id: str, classroom_id: str) -> dict:
    _school(school_id, manage=True)
    if classroom_id not in store.school_classroom_ids(school_id):
        raise HTTPException(status_code=404, detail="That classroom is not in this school.")
    store.unlink_classroom(classroom_id)
    return school_overview(school_id)


@router.post("/schools/{school_id}/members")
def add_school_member(school_id: str, body: SchoolMemberBody) -> dict:
    """Invite someone, or change the role of someone who already joined."""
    _school(school_id, manage=True)
    member = _member_with_email({m["user_id"] for m in store.school_members(school_id)}, body.email)
    if member == _user_id() and member:
        raise HTTPException(status_code=400, detail="You cannot change your own role.")
    if member:
        store.set_school_member(school_id, member, body.role)
        accounts_db.record(current_user(), f"school_{body.role}", "account", member)
    else:
        limit_user(current_user(), "invite", 60)
        accounts_db.invite(body.email, "school", school_id, body.role, _user_id())
    return school_overview(school_id)


@router.delete("/schools/{school_id}/invitations/{invitation_id}")
def cancel_school_invitation(school_id: str, invitation_id: str) -> dict:
    _school(school_id, manage=True)
    _cancel_invitation("school", school_id, invitation_id)
    return school_overview(school_id)


@router.delete("/schools/{school_id}/members/{user_id}")
def remove_school_member(school_id: str, user_id: str) -> dict:
    _school(school_id, manage=True)
    if user_id == _user_id():
        raise HTTPException(status_code=400, detail="You cannot remove yourself.")
    store.set_school_member(school_id, user_id, None)
    return school_overview(school_id)
