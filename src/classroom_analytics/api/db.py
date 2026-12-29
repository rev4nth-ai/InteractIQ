"""Relational persistence for InteractIQ.

Media stays on private disk or in private Supabase Storage. This module stores
metadata, analytics, and references. SQLite is the local fallback. When
INTERACTIQ_DATABASE_URL points at Supabase PostgreSQL, that database is used.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    create_engine,
    delete,
    event,
    select,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from classroom_analytics.api.settings import data_dir


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProfileRow(Base):
    __tablename__ = "profiles"

    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    role: Mapped[str] = mapped_column(String(32), default="teacher")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ClassroomRow(Base):
    __tablename__ = "classrooms"

    classroom_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), default="Untitled classroom")
    subject: Mapped[str | None] = mapped_column(String(120), nullable=True)
    teacher_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ClassroomMemberRow(Base):
    __tablename__ = "classroom_members"

    classroom_id: Mapped[str] = mapped_column(String(64), ForeignKey("classrooms.classroom_id"), primary_key=True)
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    role: Mapped[str] = mapped_column(String(32), default="teacher")


class SessionRow(Base):
    __tablename__ = "classroom_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    classroom_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("classrooms.classroom_id"), nullable=True, index=True)
    owner_user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(160), default="Untitled class")
    status: Mapped[str] = mapped_column(String(32), default="created", index=True)
    source_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    consent_recording: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    speaker_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lesson_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class RecordingMetadataRow(Base):
    __tablename__ = "recording_metadata"

    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), primary_key=True)
    original_filename: Mapped[str | None] = mapped_column(String(260), nullable=True)
    audio_format: Mapped[str | None] = mapped_column(String(40), nullable=True)
    sample_rate_hz: Mapped[int | None] = mapped_column(Integer, nullable=True)
    channels: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    storage_backend: Mapped[str] = mapped_column(String(40), default="local_private")
    audio_object_key: Mapped[str | None] = mapped_column(String(400), nullable=True)
    video_object_key: Mapped[str | None] = mapped_column(String(400), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SpeakerProfileRow(Base):
    __tablename__ = "speaker_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), index=True)
    speaker_id: Mapped[str] = mapped_column(String(64))
    anonymous_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    talk_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    turn_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_identity: Mapped[bool] = mapped_column(Boolean, default=False)


class SpeakerEmbeddingRow(Base):
    __tablename__ = "speaker_embeddings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), index=True)
    speaker_id: Mapped[str] = mapped_column(String(64))
    embedding_ref: Mapped[str | None] = mapped_column(String(400), nullable=True)
    dims: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TranscriptSegmentRow(Base):
    __tablename__ = "transcript_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), index=True)
    start_s: Mapped[float] = mapped_column(Float, default=0.0)
    end_s: Mapped[float] = mapped_column(Float, default=0.0)
    speaker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)


class SpeakerAttributionRow(Base):
    __tablename__ = "speaker_attributions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), index=True)
    start_s: Mapped[float] = mapped_column(Float, default=0.0)
    end_s: Mapped[float] = mapped_column(Float, default=0.0)
    speaker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    overlap_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    uncertain: Mapped[bool] = mapped_column(Boolean, default=False)


class QuestionRow(Base):
    __tablename__ = "detected_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), index=True)
    question_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    start_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    end_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    asker_speaker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    asker_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)


class TalkTimeRow(Base):
    __tablename__ = "talk_time_metrics"

    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), primary_key=True)
    teacher_talk_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    student_talk_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    silence_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    teacher_talk_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    student_talk_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    questions_teacher: Mapped[int | None] = mapped_column(Integer, nullable=True)
    questions_student: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metrics_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class LessonMetricRow(Base):
    __tablename__ = "learning_effectiveness_metrics"

    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), primary_key=True)
    lesson_relevance_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    on_topic_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    off_topic_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    concept_coverage_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class VideoAnalysisRow(Base):
    __tablename__ = "video_analysis"

    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), primary_key=True)
    status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    visible_person_tracks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProcessingJobRow(Base):
    __tablename__ = "processing_jobs"

    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), default="created", index=True)
    stage: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ReportRow(Base):
    __tablename__ = "generated_reports"

    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), primary_key=True)
    json_ref: Mapped[str | None] = mapped_column(String(400), nullable=True)
    markdown_ref: Mapped[str | None] = mapped_column(String(400), nullable=True)
    pdf_ref: Mapped[str | None] = mapped_column(String(400), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SpeakerCorrectionRow(Base):
    __tablename__ = "speaker_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), index=True)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class GroundTruthRow(Base):
    __tablename__ = "ground_truth_annotations"

    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("classroom_sessions.session_id"), primary_key=True)
    annotation_version: Mapped[str] = mapped_column(String(32), default="1.0")
    review_status: Mapped[str] = mapped_column(String(32), default="draft")
    annotator: Mapped[str | None] = mapped_column(String(80), nullable=True)
    payload_json: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


_ENGINE = None
_SESSION = None
_READER = None
_URL = None


def normalize_database_url(raw: str) -> str:
    url = raw.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    parts = urlsplit(url)
    host = parts.hostname or ""
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if "supabase" in host and "sslmode" not in query:
        query["sslmode"] = "require"
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return url


def database_url() -> str:
    raw = os.environ.get("INTERACTIQ_DATABASE_URL", "").strip()
    if raw:
        return normalize_database_url(raw)
    path = data_dir().parent / "interactiq.db"
    return f"sqlite:///{path.as_posix()}"


def database_backend() -> str:
    url = database_url()
    if url.startswith("sqlite"):
        return "sqlite"
    if "supabase" in url or "pooler.supabase.com" in url:
        return "supabase_postgresql"
    return "postgresql"


def _require_protected_tables(engine: Any) -> None:
    """Never create tables here: only the migrations switch on row level security."""
    with engine.connect() as conn:
        protected = {
            row[0]
            for row in conn.exec_driver_sql(
                "select relname from pg_class c join pg_namespace n on n.oid = c.relnamespace "
                "where n.nspname = 'public' and c.relkind = 'r' and c.relrowsecurity"
            )
        }
    missing = sorted({table.name for table in Base.metadata.sorted_tables} - protected)
    if missing:
        raise RuntimeError(f"Apply the database migrations first. Missing or unprotected tables: {', '.join(missing)}.")


IDLE_CHECK_S = 20.0


def _check_only_after_a_pause(engine: Engine) -> None:
    """Ask a connection whether it is still alive only if nobody used it for a while."""

    @event.listens_for(engine, "checkin")
    def returned(_connection: Any, record: Any) -> None:
        record.info["idle_since"] = time.monotonic()

    @event.listens_for(engine, "checkout")
    def taken(connection: Any, record: Any, _proxy: Any) -> None:
        now = time.monotonic()
        if now - record.info.get("idle_since", now) < IDLE_CHECK_S:
            return
        try:
            engine.dialect.do_ping(connection)
        except engine.dialect.loaded_dbapi.Error as exc:
            raise DisconnectionError() from exc  # the pool then opens a new connection


def read_session() -> Session:
    """
    A session that only reads.

    The database can be far away. From Sydney to Tokyo one trip takes 105 ms, and a normal
    session makes four of them for one question: is the connection alive, BEGIN, the
    question, ROLLBACK. This one makes one. Never write with it: nothing would be undone
    after an error.
    """
    init_db()
    assert _READER is not None
    return _READER()


def init_db() -> None:
    global _ENGINE, _SESSION, _READER, _URL
    url = database_url()
    if _ENGINE is not None and _URL == url:
        return
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    # hide_parameters keeps names and transcript text out of error messages and logs.
    engine = create_engine(url, future=True, connect_args=connect_args, hide_parameters=True)
    _check_only_after_a_pause(engine)
    from classroom_analytics.api import accounts_db, assessments_db, learning_db  # noqa: F401 - registers their tables

    if url.startswith("sqlite"):
        Base.metadata.create_all(engine)
    else:
        _require_protected_tables(engine)
    _ENGINE, _SESSION, _URL = engine, sessionmaker(engine, expire_on_commit=False, future=True), url
    _READER = sessionmaker(engine.execution_options(isolation_level="AUTOCOMMIT"), expire_on_commit=False, future=True)


def database_status() -> dict[str, Any]:
    try:
        init_db()
        assert _ENGINE is not None
        with _ENGINE.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        return {
            "ready": True,
            "backend": database_backend(),
            "supabase_configured": bool(os.environ.get("SUPABASE_URL", "").strip()),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ready": False,
            "backend": database_backend(),
            "supabase_configured": bool(os.environ.get("SUPABASE_URL", "").strip()),
            "error": str(exc)[:240],
        }


def upsert_classroom(doc: dict[str, Any]) -> None:
    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        row = session.get(ClassroomRow, doc["classroom_id"])
        if row is None:
            row = ClassroomRow(classroom_id=doc["classroom_id"])
            session.add(row)
        row.name = str(doc.get("name") or "Untitled classroom")
        row.subject = doc.get("subject")
        row.teacher_name = doc.get("teacher_name")
        row.owner_user_id = doc.get("owner_user_id") or row.owner_user_id
        row.updated_at = _now()
        if doc.get("owner_user_id"):
            member = session.get(ClassroomMemberRow, {"classroom_id": doc["classroom_id"], "user_id": doc["owner_user_id"]})
            if member is None:
                session.add(ClassroomMemberRow(classroom_id=doc["classroom_id"], user_id=str(doc["owner_user_id"]), role="teacher"))
        session.commit()


def upsert_session(doc: dict[str, Any], *, result: dict[str, Any] | None = None) -> None:
    init_db()
    assert _SESSION is not None
    lesson = {
        "subject": doc.get("subject"),
        "lesson_title": doc.get("lesson_title"),
        "topic": doc.get("topic"),
        "learning_objectives": doc.get("learning_objectives") or [],
        "key_concepts": doc.get("key_concepts") or [],
    }
    metrics = (result or {}).get("metrics")
    speakers = (result or {}).get("speakers") or []
    with _SESSION() as session:
        if doc.get("classroom_id"):
            classroom = session.get(ClassroomRow, doc["classroom_id"])
            if classroom is None:
                session.add(ClassroomRow(classroom_id=str(doc["classroom_id"]), name="Classroom"))
        row = session.get(SessionRow, doc["session_id"])
        if row is None:
            row = SessionRow(session_id=doc["session_id"])
            session.add(row)
        row.classroom_id = doc.get("classroom_id")
        row.owner_user_id = doc.get("owner_user_id") or row.owner_user_id
        row.title = str(doc.get("title") or "Untitled class")
        row.status = str(doc.get("status") or "created")
        row.source_type = doc.get("source_type")
        row.consent_recording = bool(doc.get("consent_recording"))
        row.duration_s = doc.get("duration_s")
        row.speaker_count = len(speakers) if speakers else row.speaker_count
        row.lesson_json = json.dumps(lesson)
        if metrics is not None:
            row.metrics_json = json.dumps(metrics)
        row.updated_at = _now()

        recording = session.get(RecordingMetadataRow, doc["session_id"])
        if recording is None:
            recording = RecordingMetadataRow(session_id=doc["session_id"])
            session.add(recording)
        recording.original_filename = doc.get("original_filename") or doc.get("upload_name")
        recording.audio_format = doc.get("audio_format")
        recording.sample_rate_hz = doc.get("sample_rate_hz")
        recording.channels = doc.get("channels")
        recording.duration_s = doc.get("duration_s")
        recording.storage_backend = str(doc.get("storage_backend") or recording.storage_backend or "local_private")
        recording.audio_object_key = doc.get("audio_object_key") or recording.audio_object_key
        recording.video_object_key = doc.get("video_object_key") or recording.video_object_key
        recording.updated_at = _now()

        job = session.get(ProcessingJobRow, doc["session_id"])
        if job is None:
            job = ProcessingJobRow(session_id=doc["session_id"])
            session.add(job)
        job.status = str(doc.get("status") or "created")
        job.stage = doc.get("stage")
        job.error = doc.get("error")
        job.updated_at = _now()
        session.commit()
    if result is not None:
        persist_analysis(doc["session_id"], result)


def persist_analysis(session_id: str, result: dict[str, Any]) -> None:
    init_db()
    assert _SESSION is not None
    intelligence = result.get("speaker_intelligence") or {}
    profiles = list(intelligence.get("profiles") or [])
    timeline = list(result.get("timeline") or [])
    words = list(result.get("words") or [])
    questions = list(result.get("questions") or [])
    metrics = result.get("metrics") or {}
    lesson = result.get("lesson_analytics") or {}
    video = result.get("video_analytics") or {}
    text_by_turn = _turn_text(timeline, words)

    with _SESSION() as session:
        for model in (
            SpeakerProfileRow,
            SpeakerEmbeddingRow,
            TranscriptSegmentRow,
            SpeakerAttributionRow,
            QuestionRow,
        ):
            session.execute(delete(model).where(model.session_id == session_id))

        for profile in profiles:
            session.add(
                SpeakerProfileRow(
                    session_id=session_id,
                    speaker_id=str(profile.get("speaker_id")),
                    anonymous_label=profile.get("anonymous_label"),
                    role=profile.get("role"),
                    talk_s=profile.get("talk_s"),
                    turn_count=profile.get("turn_count"),
                    uncertain=bool(profile.get("uncertain")),
                    verified_identity=False,
                )
            )
            session.add(
                SpeakerEmbeddingRow(
                    session_id=session_id,
                    speaker_id=str(profile.get("speaker_id")),
                    embedding_ref=f"analysis/{session_id}/speakers.json",
                    dims=None,
                )
            )

        for turn, text in text_by_turn:
            if turn.get("role") == "silence":
                continue
            session.add(
                TranscriptSegmentRow(
                    session_id=session_id,
                    start_s=float(turn.get("start_s") or 0),
                    end_s=float(turn.get("end_s") or 0),
                    speaker_id=turn.get("speaker_id"),
                    role=turn.get("role"),
                    text=text,
                )
            )

        for word in words:
            partners = word.get("overlap_speakers") or []
            session.add(
                SpeakerAttributionRow(
                    session_id=session_id,
                    start_s=float(word.get("start_s") or 0),
                    end_s=float(word.get("end_s") or 0),
                    speaker_id=word.get("speaker_id"),
                    overlap_json=json.dumps(partners) if partners else None,
                    uncertain=bool(partners),
                )
            )

        for question in questions:
            session.add(
                QuestionRow(
                    session_id=session_id,
                    question_id=question.get("id"),
                    start_s=question.get("start_s"),
                    end_s=question.get("end_s"),
                    asker_speaker_id=question.get("asker_speaker_id"),
                    asker_role=question.get("asker_role"),
                    text=question.get("text"),
                )
            )

        talk = session.get(TalkTimeRow, session_id)
        if talk is None:
            talk = TalkTimeRow(session_id=session_id)
            session.add(talk)
        talk.teacher_talk_s = metrics.get("teacher_talk_s")
        talk.student_talk_s = metrics.get("student_talk_s")
        talk.silence_s = metrics.get("silence_s")
        talk.teacher_talk_pct = metrics.get("teacher_talk_pct")
        talk.student_talk_pct = metrics.get("student_talk_pct")
        talk.questions_teacher = metrics.get("questions_teacher")
        talk.questions_student = metrics.get("questions_student")
        talk.metrics_json = json.dumps(metrics)

        lesson_row = session.get(LessonMetricRow, session_id)
        if lesson_row is None:
            lesson_row = LessonMetricRow(session_id=session_id)
            session.add(lesson_row)
        lesson_row.lesson_relevance_pct = lesson.get("lesson_relevance_pct")
        lesson_row.on_topic_s = lesson.get("on_topic_s")
        lesson_row.off_topic_s = lesson.get("off_topic_s")
        lesson_row.concept_coverage_pct = lesson.get("concept_coverage_pct")
        lesson_row.payload_json = json.dumps(lesson)

        video_row = session.get(VideoAnalysisRow, session_id)
        if video_row is None:
            video_row = VideoAnalysisRow(session_id=session_id)
            session.add(video_row)
        video_row.status = video.get("status")
        tracks = video.get("tracks") or video.get("visible_person_tracks") or []
        video_row.visible_person_tracks = len(tracks) if isinstance(tracks, list) else None
        video_row.payload_json = json.dumps(video)

        report = session.get(ReportRow, session_id)
        if report is None:
            report = ReportRow(session_id=session_id)
            session.add(report)
        report.json_ref = f"analysis/{session_id}/result_reviewed.json"
        report.markdown_ref = f"analysis/{session_id}/report.md"
        report.updated_at = _now()
        session.commit()


def store_report_pdf(session_id: str, pdf_ref: str | None) -> None:
    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        report = session.get(ReportRow, session_id)
        if report is None:
            report = ReportRow(session_id=session_id)
            session.add(report)
        report.pdf_ref = pdf_ref
        report.updated_at = _now()
        session.commit()


def store_ground_truth(session_id: str, doc: dict[str, Any]) -> None:
    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        row = session.get(GroundTruthRow, session_id)
        if row is None:
            row = GroundTruthRow(session_id=session_id, payload_json="{}")
            session.add(row)
        row.annotation_version = str(doc.get("annotation_version") or "1.0")
        row.review_status = str(doc.get("review_status") or "draft")
        row.annotator = str(doc.get("annotator") or "") or None
        row.payload_json = json.dumps(doc)
        row.updated_at = _now()
        session.commit()


def store_corrections(session_id: str, corrections: list[dict[str, Any]]) -> None:
    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        session.add(SpeakerCorrectionRow(session_id=session_id, payload_json=json.dumps(corrections)))
        session.commit()


def upsert_profile(doc: dict[str, Any]) -> None:
    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        row = session.get(ProfileRow, doc["user_id"])
        if row is None:
            row = ProfileRow(user_id=doc["user_id"])
            session.add(row)
        row.email = doc.get("email")
        row.display_name = doc.get("display_name")
        row.role = str(doc.get("role") or row.role or "teacher")
        row.updated_at = _now()
        session.commit()


def get_profile(user_id: str) -> dict[str, Any] | None:
    with read_session() as session:
        row = session.get(ProfileRow, user_id)
        if row is None:
            return None
        return {
            "user_id": row.user_id,
            "email": row.email,
            "display_name": row.display_name,
            "role": row.role,
        }


def list_profiles() -> list[dict[str, Any]]:
    with read_session() as session:
        rows = session.scalars(select(ProfileRow)).all()
        return [
            {
                "user_id": row.user_id,
                "email": row.email,
                "display_name": row.display_name,
                "role": row.role,
            }
            for row in rows
        ]


def update_profile_role(user_id: str, role: str) -> dict[str, Any] | None:
    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        row = session.get(ProfileRow, user_id)
        if row is None:
            return None
        row.role = role
        row.updated_at = _now()
        session.commit()
        return {"user_id": row.user_id, "email": row.email, "display_name": row.display_name, "role": row.role}


def list_session_rows() -> list[dict[str, Any]]:
    with read_session() as session:
        rows = session.scalars(select(SessionRow).order_by(SessionRow.created_at.desc())).all()
        return [
            {
                "session_id": row.session_id,
                "title": row.title,
                "status": row.status,
                "duration_s": row.duration_s,
                "speaker_count": row.speaker_count,
                "classroom_id": row.classroom_id,
            }
            for row in rows
        ]


def delete_session_row(session_id: str) -> None:
    init_db()
    assert _SESSION is not None
    from classroom_analytics.api.learning_db import InsightRow

    with _SESSION() as session:
        session.execute(delete(InsightRow).where(InsightRow.scope_type == "session", InsightRow.scope_id == session_id))
        for model in (
            SpeakerCorrectionRow,
            SpeakerProfileRow,
            SpeakerEmbeddingRow,
            TranscriptSegmentRow,
            SpeakerAttributionRow,
            QuestionRow,
            GroundTruthRow,
        ):
            session.execute(delete(model).where(model.session_id == session_id))
        for model in (RecordingMetadataRow, TalkTimeRow, LessonMetricRow, VideoAnalysisRow, ProcessingJobRow, ReportRow, SessionRow):
            row = session.get(model, session_id)
            if row is not None:
                session.delete(row)
        session.commit()


def _turn_text(timeline: list[dict[str, Any]], words: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
    rows = []
    for turn in timeline:
        start = float(turn.get("start_s") or 0)
        end = float(turn.get("end_s") or start)
        text = " ".join(
            str(word.get("text") or "")
            for word in words
            if float(word.get("start_s") or 0) >= start - 0.05 and float(word.get("start_s") or 0) < end + 0.05
        ).strip()
        rows.append((turn, text))
    return rows


def list_classroom_docs() -> list[dict[str, Any]]:
    """Classrooms with their members, in the shape used by the local JSON store."""
    with read_session() as session:
        # One question for both tables, because the database can be far away.
        joined = session.execute(
            select(ClassroomRow, ClassroomMemberRow.user_id, ClassroomMemberRow.role).join(
                ClassroomMemberRow, ClassroomMemberRow.classroom_id == ClassroomRow.classroom_id, isouter=True
            )
        ).all()
        rows = {row.classroom_id: row for row, _, _ in joined}
        members: dict[str, list[dict[str, Any]]] = {}
        for row, user_id, role in joined:
            if user_id is not None:
                members.setdefault(row.classroom_id, []).append({"user_id": user_id, "role": role})
        return [
            {
                "classroom_id": row.classroom_id,
                "name": row.name,
                "subject": row.subject,
                "teacher_name": row.teacher_name,
                "owner_user_id": row.owner_user_id,
                "members": members.get(row.classroom_id, []),
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }
            for row in rows.values()
        ]


def set_classroom_member(classroom_id: str, user_id: str, role: str | None) -> None:
    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        row = session.get(ClassroomMemberRow, {"classroom_id": classroom_id, "user_id": user_id})
        if role is None:
            if row is not None:
                session.delete(row)
        elif row is None:
            session.add(ClassroomMemberRow(classroom_id=classroom_id, user_id=user_id, role=role))
        else:
            row.role = role
        session.commit()
