"""FastAPI integration for InteractIQ class sessions."""

from __future__ import annotations

import logging
import os
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator
from starlette.datastructures import UploadFile

from classroom_analytics import __version__
from classroom_analytics.api import accounts_db, classrooms, lesson_meaning, review_store, sessions
from classroom_analytics.api.access import (
    can_access_classroom,
    can_access_session,
    can_edit_classroom,
    can_edit_session,
    can_manage_users,
    current_user,
    session_or_404,
    set_current_user,
)
from classroom_analytics.api.auth import (
    AuthError,
    auth_required,
    authenticate_header,
    login,
    logout,
    recover,
    refresh,
    signup,
    update_password,
)
from classroom_analytics.api.accounts_routes import router as accounts_router
from classroom_analytics.api.annotation_routes import router as annotation_router
from classroom_analytics.api.assessment_routes import router as assessment_router
from classroom_analytics.api.db import get_profile, list_profiles, update_profile_role
from classroom_analytics.api.drive import DriveAccessError, download_drive_file, inspect_drive_url
from classroom_analytics.api.ingest import clear_uploads, ensure_can_receive, ensure_space, store_existing_file, store_upload
from classroom_analytics.api.learning_routes import router as learning_router
from classroom_analytics.api.protection import Guard, limit_sign_in, limit_user
from classroom_analytics.api.report_loader import load_report_result as _load_report_result
from classroom_analytics.api.settings import cors_origins, frontend_dist, google_client_id, public_base_url, video_analysis_enabled
from classroom_analytics.api.sources import SourceUrlError
from classroom_analytics.api.worker import rebuild_report, reconcile_session, report_markdown, save_shown_report, start_analysis
from classroom_analytics.api.youtube import inspect_youtube_url
from classroom_analytics.pipeline.question_kinds import PURPOSE_TEXT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("interactiq.api")

_SHOW_DOCS = os.environ.get("INTERACTIQ_API_DOCS", "").strip() == "1"  # for developers; off on a public server
app = FastAPI(
    title="InteractIQ API",
    version=__version__,
    description="Class-session API.",
    docs_url="/docs" if _SHOW_DOCS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _SHOW_DOCS else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

_PUBLIC_API = {
    "/api/health",
    "/api/config",
    "/api/auth/signup",
    "/api/auth/login",
    "/api/auth/refresh",
    "/api/auth/recover",
}


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/") or request.method == "OPTIONS" or path in _PUBLIC_API:
        set_current_user(None)
        return await call_next(request)
    try:
        # Token checks call Supabase. Run them off the event loop so one slow check
        # does not stall every other request.
        user = await run_in_threadpool(authenticate_header, request.headers.get("authorization"))
    except AuthError as exc:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status)
    set_current_user(user)
    return await call_next(request)


app.add_middleware(Guard)  # added last, so it runs first


@app.exception_handler(RequestValidationError)
async def explain_invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Say what is wrong without repeating what was sent. It may be a password or a name."""
    problems = []
    for error in exc.errors()[:3]:
        where = [str(part)[:40] for part in error.get("loc", ()) if part not in {"body", "query", "path"}]
        message = str(error.get("msg") or "is not valid").removeprefix("Value error, ")
        problems.append(f"{' '.join(where).replace('_', ' ')}: {message}" if where else message)
    return JSONResponse({"detail": "; ".join(problems) or "The request is not valid."}, status_code=422)


try:
    from classroom_analytics.api.db import init_db

    init_db()
except Exception as exc:  # noqa: BLE001
    log.info("database init skipped: %s", exc)


ShortText = Annotated[str, Field(max_length=300)]
SpeakerId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Seconds = Annotated[float, Field(ge=0, le=86_400, allow_inf_nan=False)]


class SessionCreate(BaseModel):
    title: str = Field(default="Untitled class", max_length=160)
    source_type: str = Field(default="live_meeting", max_length=40)
    source_platform: str | None = Field(default=None, max_length=40)
    source_url: str | None = Field(default=None, max_length=500)
    consent_recording: bool = False
    classroom_id: str | None = Field(default=None, max_length=64)
    subject: str | None = Field(default=None, max_length=120)
    lesson_title: str | None = Field(default=None, max_length=160)
    topic: str | None = Field(default=None, max_length=160)
    learning_objectives: list[ShortText] = Field(default_factory=list, max_length=60)
    key_concepts: list[ShortText] = Field(default_factory=list, max_length=60)
    syllabus_text: str | None = Field(default=None, max_length=8000)
    # The teacher confirms that everyone recorded agreed to it. Off unless chosen.
    analyse_video: bool = False


class Correction(BaseModel):
    action: Literal[
        "update", "set_role", "relabel", "merge", "reassign_turn", "mark_uncertain", "edit_text", "set_question", "add_question", "set_reply"
    ] = "update"
    speaker_id: SpeakerId | None = None
    role: Literal["teacher", "student"] | None = None
    new_speaker_id: SpeakerId | None = None
    into_speaker_id: SpeakerId | None = None
    start_s: Seconds | None = None
    end_s: Seconds | None = None
    note: str | None = Field(default=None, max_length=300)
    text: str | None = Field(default=None, max_length=6000)
    question_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")
    verdict: Literal["confirmed", "rejected"] | None = None
    purpose: str | None = Field(default=None, max_length=40)
    reply: Literal["replied", "no_reply"] | None = None

    @model_validator(mode="after")
    def complete(self) -> "Correction":
        if self.purpose is not None and self.purpose not in PURPOSE_TEXT:
            raise ValueError("choose one of the listed question purposes")
        if self.action in {"set_question", "set_reply"}:
            if not self.question_id or not (self.verdict if self.action == "set_question" else self.reply):
                raise ValueError("name the question and what is right")
            return self
        if self.action in {"edit_text", "add_question"} and self.text is None:
            raise ValueError("write the text")
        if self.action == "add_question" and not str(self.text).strip():
            raise ValueError("write the question")
        if self.action in {"reassign_turn", "mark_uncertain", "edit_text", "add_question"}:
            if self.start_s is None or self.end_s is None or self.end_s <= self.start_s:
                raise ValueError("give a start time and a later end time")
        if self.action not in {"mark_uncertain", "edit_text"} and not self.speaker_id:
            raise ValueError("name a speaker")
        if self.action == "set_role" and not self.role:
            raise ValueError("choose teacher or student")
        if self.action in {"relabel", "merge"} and not (self.new_speaker_id or self.into_speaker_id):
            raise ValueError("name the other speaker")
        return self


class LessonPlan(BaseModel):
    subject: str | None = Field(default=None, max_length=120)
    lesson_title: str | None = Field(default=None, max_length=160)
    topic: str | None = Field(default=None, max_length=160)
    learning_objectives: list[ShortText] = Field(default_factory=list, max_length=60)
    key_concepts: list[ShortText] = Field(default_factory=list, max_length=60)
    syllabus_text: str | None = Field(default=None, max_length=8000)


class SpeakerCorrectionBody(BaseModel):
    corrections: list[Correction] = Field(default_factory=list, max_length=500)
    # False appends to the correction log. True replaces it; an empty list then
    # restores the automated result.
    replace: bool = False


class ClassroomCreate(BaseModel):
    name: str = Field(default="Untitled classroom", max_length=160)
    subject: str | None = Field(default=None, max_length=120)
    teacher_name: str | None = Field(default=None, max_length=160)


class SourceUrlBody(BaseModel):
    url: str = Field(min_length=8, max_length=500)


class AuthBody(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    display_name: str | None = Field(default=None, max_length=160)


class RefreshBody(BaseModel):
    refresh_token: str = Field(min_length=8, max_length=4096)


class RecoverBody(BaseModel):
    email: str = Field(min_length=3, max_length=200)


class PasswordBody(BaseModel):
    password: str = Field(min_length=8, max_length=200)


class RoleBody(BaseModel):
    role: str = Field(min_length=4, max_length=32)


class DriveImportBody(BaseModel):
    file_id: str = Field(min_length=8, max_length=128)
    access_token: str = Field(min_length=8, max_length=4096)
    url: str | None = Field(default=None, max_length=500)


MAX_WAITING_PER_USER = 6


@app.get("/api/health")
def health() -> dict:
    """Anyone can call this, so it says little and costs nothing. See /api/admin/status."""
    return {"status": "ok", "auth_required": auth_required()}


@app.get("/api/config")
def public_config() -> dict:
    return {
        "public_base_url": public_base_url(),
        "google_client_id": google_client_id(),
        "google_drive_configured": bool(google_client_id()),
        "youtube_download": False,
        "drive_scope": "https://www.googleapis.com/auth/drive.file",
        "video_analysis": video_analysis_enabled(),
        "auth_required": auth_required(),
    }


@app.post("/api/auth/signup")
def auth_signup(body: AuthBody, request: Request) -> dict:
    limit_sign_in(request, "signup", body.email)
    try:
        return signup(body.email, body.password, body.display_name)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@app.post("/api/auth/login")
def auth_login(body: AuthBody, request: Request) -> dict:
    limit_sign_in(request, "login", body.email)
    try:
        return login(body.email, body.password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@app.post("/api/auth/refresh")
def auth_refresh(body: RefreshBody, request: Request) -> dict:
    limit_sign_in(request, "refresh")
    try:
        return refresh(body.refresh_token)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@app.post("/api/auth/recover")
def auth_recover(body: RecoverBody, request: Request) -> dict:
    limit_sign_in(request, "recover", body.email)
    try:
        return recover(body.email)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@app.post("/api/auth/logout")
def auth_logout(request: Request) -> dict:
    header = request.headers.get("authorization") or ""
    token = header.split(" ", 1)[1].strip() if header.lower().startswith("bearer ") else ""
    if token:
        logout(token)
    return {"logged_out": True}


@app.post("/api/auth/update-password")
def auth_update_password(body: PasswordBody, request: Request) -> dict:
    header = request.headers.get("authorization") or ""
    token = header.split(" ", 1)[1].strip() if header.lower().startswith("bearer ") else ""
    try:
        return update_password(token, body.password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@app.get("/api/auth/me")
def auth_me() -> dict:
    user = current_user()
    return {
        "user_id": user.get("user_id"),
        "email": user.get("email"),
        "display_name": user.get("display_name"),
        "role": user.get("role"),
        "auth_disabled": bool(user.get("auth_disabled")),
        "pending": bool(user.get("pending")),
        "invitations": len(accounts_db.pending_for(user.get("email"))),
    }


@app.get("/api/users")
def auth_users() -> dict:
    if not can_manage_users():
        raise HTTPException(status_code=403, detail="Only an admin can list users.")
    waiting = accounts_db.waiting_accounts()
    return {"users": [{**row, "pending": row["user_id"] in waiting} for row in list_profiles()]}


@app.post("/api/users/{user_id}/role")
def auth_set_role(user_id: str, body: RoleBody) -> dict:
    if not can_manage_users():
        raise HTTPException(status_code=403, detail="Only an admin can change roles.")
    if body.role not in {"admin", "teacher", "student", "reviewer"}:
        raise HTTPException(status_code=400, detail="Unknown role.")
    before = get_profile(user_id)
    if before is None:
        raise HTTPException(status_code=404, detail="User profile not found.")
    if before["role"] == "admin" and body.role != "admin" and accounts_db.count_admins() <= 1:
        raise HTTPException(status_code=409, detail="Make someone else an admin first. The site needs at least one.")
    updated = update_profile_role(user_id, body.role)
    accounts_db.close_request(user_id, current_user().get("user_id"))
    accounts_db.record(current_user(), f"role_{body.role}", "account", user_id)
    return updated or before


@app.post("/api/sources/youtube/inspect")
def youtube_inspect(body: SourceUrlBody) -> dict:
    try:
        return inspect_youtube_url(body.url)
    except SourceUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sources/drive/inspect")
def drive_inspect(body: SourceUrlBody) -> dict:
    try:
        payload = inspect_drive_url(body.url)
    except SourceUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    payload["google_drive_configured"] = bool(google_client_id())
    if not google_client_id():
        payload["message"] = (
            "Google Drive import is not configured. Set INTERACTIQ_GOOGLE_CLIENT_ID "
            "and authorize a Google Cloud OAuth client. InteractIQ never asks for a Google password."
        )
    return payload


@app.get("/api/classrooms")
def get_classrooms() -> dict:
    user = current_user()
    rows = [row for row in classrooms.list_classrooms() if can_access_classroom(row, user)]
    return {"classrooms": rows}


@app.post("/api/classrooms")
def create_classroom(body: ClassroomCreate) -> dict:
    user = current_user()
    if not user.get("auth_disabled") and user.get("role") not in {"admin", "teacher"}:
        raise HTTPException(status_code=403, detail="Only a teacher or admin can create a classroom.")
    return classrooms.create_classroom(
        body.name,
        subject=body.subject,
        teacher_name=body.teacher_name,
        owner_user_id=user.get("user_id"),
    )


@app.get("/api/compare")
def compare_sessions(left_id: str, right_id: str) -> dict:
    left = _completed_result(left_id)
    right = _completed_result(right_id)
    return {
        "left": _compare_summary(left_id, left),
        "right": _compare_summary(right_id, right),
        "disclaimer": "Comparison uses stored session analytics. It is not a ranking of teaching quality.",
    }


@app.get("/api/sessions")
def get_sessions() -> dict:
    user = current_user()
    known = {row["classroom_id"]: row for row in classrooms.list_classrooms()}
    return {"sessions": [row for row in sessions.list_sessions() if can_access_session(row, user, known=known)]}


@app.post("/api/sessions")
def create_session(body: SessionCreate) -> dict:
    user = current_user()
    if not user.get("auth_disabled") and user.get("role") not in {"admin", "teacher"}:
        raise HTTPException(status_code=403, detail="Only a teacher or admin can start a session.")
    limit_user(user, "session", 60)
    allowed = {"live_meeting", "youtube", "google_drive", "local_file"}
    source_type = body.source_type if body.source_type in allowed else "live_meeting"
    if body.classroom_id:
        try:
            classroom = classrooms.get_classroom(body.classroom_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Classroom not found.") from exc
        if not can_edit_classroom(classroom, user):
            raise HTTPException(status_code=403, detail="Only a teacher of this classroom can add a session to it.")
    doc = sessions.create_session(
        body.title,
        source_type=source_type,
        source_platform=body.source_platform,
        source_url=body.source_url,
        consent_recording=body.consent_recording,
        classroom_id=body.classroom_id,
        subject=body.subject,
        lesson_title=body.lesson_title,
        topic=body.topic,
        learning_objectives=body.learning_objectives,
        key_concepts=body.key_concepts,
        syllabus_text=body.syllabus_text,
        owner_user_id=user.get("user_id"),
        analyse_video=body.analyse_video and body.consent_recording,
    )
    log.info("created session %s source=%s", doc["session_id"], source_type)
    return sessions.public_session(doc)


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict:
    doc = session_or_404(session_id)
    return {**sessions.public_session(doc), "can_edit": can_edit_session(doc)}


def _ready_to_receive(session_id: str) -> None:
    doc = session_or_404(session_id, edit=True)
    limit_user(current_user(), "upload", 40)
    ensure_can_receive(doc)
    ensure_space(sessions.session_dir(session_id))


@app.post("/api/sessions/{session_id}/recording")
async def upload_recording(session_id: str, request: Request) -> dict:
    """Multipart form: ``file`` is the class recording, ``mic`` the optional teacher microphone."""
    # Checked before the body is read, so a stranger cannot fill the disk.
    await run_in_threadpool(_ready_to_receive, session_id)
    async with request.form(max_files=2, max_fields=4) as form:
        file, mic = form.get("file"), form.get("mic")
        if not isinstance(file, UploadFile):
            raise HTTPException(status_code=422, detail="Attach a recording.")
        stored = await store_upload(session_id, file, mic=mic if isinstance(mic, UploadFile) else None)
    log.info(
        "stored recording for session %s bytes=%s mic_bytes=%s",
        session_id,
        stored.get("upload_bytes"),
        stored.get("mic_reference_bytes"),
    )
    return sessions.public_session(stored)


@app.post("/api/sessions/{session_id}/drive")
def import_drive(session_id: str, body: DriveImportBody) -> dict:
    _ready_to_receive(session_id)
    if not google_client_id():
        raise HTTPException(
            status_code=503,
            detail="Google Drive import is not configured on this backend.",
        )
    dest_dir = sessions.session_dir(session_id) / "uploads"
    clear_uploads(dest_dir)
    try:
        downloaded = download_drive_file(
            file_id=body.file_id,
            access_token=body.access_token,
            dest_dir=dest_dir,
        )
    except DriveAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    stored = store_existing_file(
        session_id,
        downloaded["path"],
        original_filename=str(downloaded["filename"]),
        source_type="google_drive",
        source_url=body.url,
    )
    log.info("imported Drive file for session %s bytes=%s", session_id, downloaded["bytes"])
    return sessions.public_session(stored)


@app.post("/api/sessions/{session_id}/analyze")
def analyze_session(session_id: str) -> dict:
    doc = session_or_404(session_id, edit=True)
    if not doc.get("consent_recording"):
        raise HTTPException(status_code=403, detail="Recording consent is required before analysis.")
    user = current_user()
    limit_user(user, "analyse", 40)
    if user.get("user_id") and doc.get("status") != "processing":
        waiting = sum(1 for row in sessions.list_sessions() if row["status"] == "processing" and row["owner_user_id"] == user["user_id"])
        if waiting >= MAX_WAITING_PER_USER:
            raise HTTPException(status_code=429, detail=f"You already have {waiting} recordings waiting. Try again when one finishes.")
    try:
        return start_analysis(session_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail="Upload a recording before analysis.") from exc


@app.get("/api/sessions/{session_id}/status")
def session_status(session_id: str) -> dict:
    session_or_404(session_id)
    doc = reconcile_session(session_id)
    public = sessions.public_session(doc)
    started = doc.get("processing_started_at")
    public["elapsed_processing_s"] = None
    if started and doc.get("status") == "processing":
        from datetime import datetime, timezone

        try:
            t0 = datetime.fromisoformat(str(started))
            public["elapsed_processing_s"] = max(
                0.0, (datetime.now(timezone.utc) - t0).total_seconds()
            )
        except ValueError:
            public["elapsed_processing_s"] = None
    elif doc.get("processing_started_at") and doc.get("processing_finished_at"):
        from datetime import datetime

        try:
            t0 = datetime.fromisoformat(str(doc["processing_started_at"]))
            t1 = datetime.fromisoformat(str(doc["processing_finished_at"]))
            public["elapsed_processing_s"] = max(0.0, (t1 - t0).total_seconds())
        except ValueError:
            public["elapsed_processing_s"] = None
    return public


@app.get("/api/sessions/{session_id}/report")
def session_report(session_id: str) -> JSONResponse:
    doc = session_or_404(session_id)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Report is not ready.")
    result_path = sessions.analysis_dir(session_id) / "result.json"
    if not result_path.is_file():
        raise HTTPException(status_code=404, detail="Report file is missing.")
    result = _load_report_result(session_id)
    payload = {
        "session": {**sessions.public_session(doc), "can_edit": can_edit_session(doc), "syllabus_text": doc.get("syllabus_text")},
        "result": result,
        "disclaimer": (
            "Speaker roles, question detection, and lesson-alignment scores are automated estimates. "
            "They have not been human-verified and are not proof of learning."
        ),
    }
    return JSONResponse(payload)


@app.get("/api/sessions/{session_id}/speakers")
def session_speakers(session_id: str) -> dict:
    doc = session_or_404(session_id)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Speaker analytics are not ready.")
    result = _load_report_result(session_id)
    return {"session_id": session_id, "speaker_intelligence": result.get("speaker_intelligence")}


@app.post("/api/sessions/{session_id}/speaker-corrections")
def session_speaker_corrections(session_id: str, body: SpeakerCorrectionBody) -> dict:
    doc = session_or_404(session_id)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Wait for analysis before correcting speakers.")
    corrections = [item.model_dump(exclude_none=True) for item in body.corrections]
    with review_store.EDITING:
        log_entries = review_store.add_corrections(session_id, corrections, replace=body.replace)
        result = _load_report_result(session_id)
        review_store.save_reviewed(session_id, result)
    accounts_db.record(current_user(), "correct_speakers", "session", session_id, doc.get("classroom_id"))
    try:
        from classroom_analytics.api.db import store_corrections

        store_corrections(session_id, corrections)
    except Exception as exc:  # noqa: BLE001
        log.info("correction persistence skipped for session %s: %s", session_id, exc)
    save_shown_report(session_id)
    return {
        "session_id": session_id,
        "corrections": log_entries,
        "metrics": result.get("metrics"),
        "speaker_intelligence": result.get("speaker_intelligence"),
    }


@app.get("/api/sessions/{session_id}/lesson")
def session_lesson(session_id: str) -> dict:
    doc = session_or_404(session_id)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Lesson analytics are not ready.")
    result = _load_report_result(session_id)
    return {"session_id": session_id, "lesson_analytics": result.get("lesson_analytics"), "comparing_meaning": lesson_meaning.is_running(session_id)}


@app.post("/api/sessions/{session_id}/lesson")
def set_session_lesson(session_id: str, body: LessonPlan) -> dict:
    """Set or change the lesson plan of a finished class. The recording is not analysed again."""
    doc = session_or_404(session_id, edit=True)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Wait for the analysis to finish.")
    limit_user(current_user(), "lesson_plan", 120)
    plan = {
        key: ([item.strip() for item in value if item.strip()] if isinstance(value, list) else (value or "").strip() or None)
        for key, value in body.model_dump().items()
    }
    sessions.update_session(session_id, **plan)
    result = rebuild_report(session_id)
    comparing = lesson_meaning.start(session_id)
    accounts_db.record(current_user(), "lesson_plan", "session", session_id, doc.get("classroom_id"))
    return {"session_id": session_id, "lesson_analytics": result.get("lesson_analytics"), "comparing_meaning": comparing}


@app.get("/api/sessions/{session_id}/video")
def session_video(session_id: str) -> dict:
    session_or_404(session_id)
    result = _load_report_result(session_id) if sessions.read_session(session_id).get("status") == "completed" else {}
    return {"session_id": session_id, "video_analytics": result.get("video_analytics") or {"enabled": False, "status": "skipped"}}


@app.get("/api/sessions/{session_id}/transcript")
def session_transcript(session_id: str) -> dict:
    doc = session_or_404(session_id)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Transcript is not ready.")
    result = _load_report_result(session_id)
    return {"session_id": session_id, "words": result.get("words") or [], "timeline": result.get("timeline") or []}


@app.get("/api/sessions/{session_id}/report.pdf")
def session_report_pdf(session_id: str) -> FileResponse:
    doc = session_or_404(session_id)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Report is not ready.")
    from classroom_analytics.api.pdf_report import build_pdf

    result = _load_report_result(session_id)
    pdf_path = sessions.analysis_dir(session_id) / "report.pdf"
    build_pdf(pdf_path, sessions.public_session(doc), result)
    try:
        from classroom_analytics.api.storage import upload_private_file

        stored = upload_private_file("reports", f"{session_id}/report.pdf", pdf_path, "application/pdf")
        if stored.get("uploaded"):
            sessions.update_session(session_id, pdf_object_key=stored.get("object_key"))
        from classroom_analytics.api.db import store_report_pdf

        store_report_pdf(session_id, stored.get("object_key") or f"analysis/{session_id}/report.pdf")
    except Exception as exc:  # noqa: BLE001
        log.info("pdf storage sync skipped for session %s: %s", session_id, exc)
    return FileResponse(pdf_path, media_type="application/pdf", filename=f"interactiq-{session_id}.pdf")


@app.get("/api/sessions/{session_id}/report.md")
def session_report_markdown(session_id: str) -> Response:
    if session_or_404(session_id).get("status") != "completed":
        raise HTTPException(status_code=404, detail="Markdown report is not ready.")
    headers = {"Content-Disposition": f'attachment; filename="interactiq-{session_id}.md"'}
    return Response(report_markdown(session_id), media_type="text/markdown", headers=headers)


@app.delete("/api/sessions/{session_id}")
def remove_session(session_id: str) -> dict:
    doc = session_or_404(session_id, edit=True)
    if doc.get("status") == "processing":
        raise HTTPException(
            status_code=409,
            detail="Wait for analysis to finish before deleting this session.",
        )
    try:
        sessions.delete_session(session_id)
    except sessions.SessionDeleteError as exc:
        log.warning("session %s was not fully deleted: %s", session_id, exc)
        raise HTTPException(
            status_code=502,
            detail=f"This session was not deleted. {exc} Try again, or contact an administrator.",
        ) from exc
    log.info("deleted session %s by user %s", session_id, current_user().get("user_id"))
    accounts_db.record(current_user(), "delete_session", "session", session_id, doc.get("classroom_id"))
    return {"deleted": True, "session_id": session_id}


def _completed_result(session_id: str) -> dict:
    doc = session_or_404(session_id)
    if doc.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Both sessions must have completed reports.")
    return {"session": sessions.public_session(doc), "result": _load_report_result(session_id)}


def _compare_summary(session_id: str, payload: dict) -> dict:
    result = payload["result"]
    metrics = result.get("metrics") or {}
    lesson = result.get("lesson_analytics") or {}
    return {
        "session_id": session_id,
        "title": payload["session"].get("title"),
        "duration_s": (result.get("meta") or {}).get("duration_s"),
        "teacher_talk_s": metrics.get("teacher_talk_s"),
        "student_talk_s": metrics.get("student_talk_s"),
        "speaker_count": len(result.get("speakers") or []),
        "questions": (metrics.get("questions_teacher") or 0) + (metrics.get("questions_student") or 0),
        "lesson_relevance_pct": lesson.get("lesson_relevance_pct"),
    }


def _mount_frontend() -> None:
    dist = frontend_dist()
    index = dist / "index.html"
    assets = dist / "assets"
    if not index.is_file():
        return
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found.")
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist.resolve())
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Not found.") from exc
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)


app.include_router(accounts_router)
app.include_router(annotation_router)
app.include_router(assessment_router)
app.include_router(learning_router)
_mount_frontend()


def main() -> None:
    import uvicorn

    from classroom_analytics.api.settings import host, port

    uvicorn.run(
        "classroom_analytics.api.app:app",
        host=host(),
        port=port(),
        reload=False,
    )


if __name__ == "__main__":
    main()
