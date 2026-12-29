"""Tables and queries for schools, students, assessments, materials, and insights.

PostgreSQL gets these tables from ``db/migrations/005_learning_intelligence.sql``.
SQLite (local use and tests) creates them from the models below. SQLite does not
enforce cascades here, so deletes remove child rows explicitly.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, Uuid, delete, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from classroom_analytics.api import db
from classroom_analytics.api.db import Base, _now, read_session


def _fk(target: str, **kwargs: Any) -> Mapped[str]:
    return mapped_column(String(64), ForeignKey(target, ondelete="CASCADE"), **kwargs)


class SchoolRow(Base):
    __tablename__ = "schools"
    school_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    created_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SchoolMemberRow(Base):
    __tablename__ = "school_members"
    school_id: Mapped[str] = _fk("schools.school_id", primary_key=True)
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    role: Mapped[str] = mapped_column(String(32), default="coordinator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SchoolClassroomRow(Base):
    __tablename__ = "school_classrooms"
    classroom_id: Mapped[str] = _fk("classrooms.classroom_id", primary_key=True)
    school_id: Mapped[str] = _fk("schools.school_id", index=True)


class StudentRow(Base):
    __tablename__ = "students"
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    classroom_id: Mapped[str] = _fk("classrooms.classroom_id", index=True)
    display_name: Mapped[str] = mapped_column(String(160))
    external_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AssessmentRow(Base):
    __tablename__ = "assessments"
    assessment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    classroom_id: Mapped[str] = _fk("classrooms.classroom_id", index=True)
    title: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(32), default="quiz")
    held_on: Mapped[date] = mapped_column(Date)
    created_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AssessmentItemRow(Base):
    __tablename__ = "assessment_items"
    item_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    assessment_id: Mapped[str] = _fk("assessments.assessment_id", index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    topic: Mapped[str] = mapped_column(String(120))
    prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    max_marks: Mapped[float] = mapped_column(Float)


class AssessmentScoreRow(Base):
    __tablename__ = "assessment_scores"
    item_id: Mapped[str] = _fk("assessment_items.item_id", primary_key=True)
    student_id: Mapped[str] = _fk("students.student_id", primary_key=True, index=True)
    marks: Mapped[float] = mapped_column(Float)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)


class MaterialRow(Base):
    __tablename__ = "materials"
    material_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    classroom_id: Mapped[str] = _fk("classrooms.classroom_id", index=True)
    title: Mapped[str] = mapped_column(String(160))
    filename: Mapped[str | None] = mapped_column(String(260), nullable=True)
    kind: Mapped[str] = mapped_column(String(16))
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    embed_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    outline_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class MaterialChunkRow(Base):
    __tablename__ = "material_chunks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    material_id: Mapped[str] = _fk("materials.material_id", index=True)
    classroom_id: Mapped[str] = _fk("classrooms.classroom_id", index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    locator: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    dims: Mapped[int | None] = mapped_column(Integer, nullable=True)


class InsightRow(Base):
    __tablename__ = "ai_insights"
    insight_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    scope_type: Mapped[str] = mapped_column(String(16), index=True)
    scope_id: Mapped[str] = mapped_column(String(64), index=True)
    classroom_id: Mapped[str | None] = _fk("classrooms.classroom_id", nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    request_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    sources_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def new_id() -> str:
    return uuid.uuid4().hex


def open_session() -> Session:
    db.init_db()
    assert db._SESSION is not None
    return db._SESSION()


def _doc(row: Any, *skip: str) -> dict[str, Any]:
    out = {}
    for column in row.__table__.columns:
        if column.name in skip:
            continue
        value = getattr(row, column.name)
        out[column.name] = value.isoformat() if isinstance(value, (date, datetime)) else value
    return out


# --- students and assessments


def list_students(classroom_id: str) -> list[dict[str, Any]]:
    with read_session() as s:
        rows = s.scalars(select(StudentRow).where(StudentRow.classroom_id == classroom_id).order_by(StudentRow.display_name))
        return [_doc(row) for row in rows]


def get_student(student_id: str) -> dict[str, Any] | None:
    with read_session() as s:
        row = s.get(StudentRow, student_id)
        return _doc(row) if row else None


def add_student(classroom_id: str, display_name: str, external_ref: str | None) -> dict[str, Any]:
    with open_session() as s:
        row = StudentRow(student_id=new_id(), classroom_id=classroom_id, display_name=display_name, external_ref=external_ref)
        s.add(row)
        s.commit()
        return _doc(row)


def delete_student(student_id: str) -> None:
    """Remove a student with every mark and generated text about them."""
    from classroom_analytics.api.assessments_db import MarkChangeRow

    with open_session() as s:
        s.execute(delete(MarkChangeRow).where(MarkChangeRow.student_id == student_id))
        s.execute(delete(AssessmentScoreRow).where(AssessmentScoreRow.student_id == student_id))
        s.execute(delete(InsightRow).where(InsightRow.scope_type == "student", InsightRow.scope_id == student_id))
        s.execute(delete(StudentRow).where(StudentRow.student_id == student_id))
        s.commit()


def assessment_data(classroom_id: str) -> tuple[list[dict], list[dict], list[dict]]:
    with read_session() as s:
        assessments = list(s.scalars(select(AssessmentRow).where(AssessmentRow.classroom_id == classroom_id)))
        ids = [a.assessment_id for a in assessments]
        items = list(s.scalars(select(AssessmentItemRow).where(AssessmentItemRow.assessment_id.in_(ids)))) if ids else []
        item_ids = [i.item_id for i in items]
        scores = list(s.scalars(select(AssessmentScoreRow).where(AssessmentScoreRow.item_id.in_(item_ids)))) if item_ids else []
        return [_doc(a) for a in assessments], [_doc(i) for i in items], [_doc(x) for x in scores]


def get_assessment(assessment_id: str) -> dict[str, Any] | None:
    with read_session() as s:
        row = s.get(AssessmentRow, assessment_id)
        return _doc(row) if row else None


def delete_assessment(assessment_id: str) -> None:
    from classroom_analytics.api.assessments_db import MarkChangeRow, QuizKeyRow

    with open_session() as s:
        items = select(AssessmentItemRow.item_id).where(AssessmentItemRow.assessment_id == assessment_id)
        s.execute(delete(MarkChangeRow).where(MarkChangeRow.assessment_id == assessment_id))
        s.execute(delete(QuizKeyRow).where(QuizKeyRow.item_id.in_(items)))
        s.execute(delete(AssessmentScoreRow).where(AssessmentScoreRow.item_id.in_(items)))
        s.execute(delete(AssessmentItemRow).where(AssessmentItemRow.assessment_id == assessment_id))
        s.execute(delete(AssessmentRow).where(AssessmentRow.assessment_id == assessment_id))
        s.commit()


def delete_classroom_data(classroom_id: str) -> None:
    """Remove a classroom row and everything taught, marked, or generated in it."""
    from classroom_analytics.api.assessments_db import MarkChangeRow, QuizKeyRow

    with open_session() as s:
        assessments = select(AssessmentRow.assessment_id).where(AssessmentRow.classroom_id == classroom_id)
        items = select(AssessmentItemRow.item_id).where(AssessmentItemRow.assessment_id.in_(assessments))
        s.execute(delete(MarkChangeRow).where(MarkChangeRow.assessment_id.in_(assessments)))
        s.execute(delete(QuizKeyRow).where(QuizKeyRow.item_id.in_(items)))
        s.execute(delete(AssessmentScoreRow).where(AssessmentScoreRow.item_id.in_(items)))
        s.execute(delete(AssessmentItemRow).where(AssessmentItemRow.assessment_id.in_(assessments)))
        for model in (
            AssessmentRow, StudentRow, MaterialChunkRow, MaterialRow, InsightRow, SchoolClassroomRow, db.ClassroomMemberRow, db.ClassroomRow,
        ):
            s.execute(delete(model).where(model.classroom_id == classroom_id))
        s.commit()


def has_sessions(classroom_id: str) -> bool:
    with read_session() as s:
        return s.scalars(select(db.SessionRow.session_id).where(db.SessionRow.classroom_id == classroom_id).limit(1)).first() is not None


# --- materials


def save_material(classroom_id: str, doc: dict[str, Any], chunks: list[dict[str, str]], created_by: str | None) -> dict[str, Any]:
    with open_session() as s:
        row = MaterialRow(
            material_id=new_id(),
            classroom_id=classroom_id,
            title=doc["title"],
            filename=doc.get("filename"),
            kind=doc["kind"],
            char_count=sum(len(c["text"]) for c in chunks),
            chunk_count=len(chunks),
            outline_json=json.dumps(doc.get("outline") or []),
            created_by=created_by,
        )
        s.add(row)
        s.flush()
        for position, chunk in enumerate(chunks):
            s.add(
                MaterialChunkRow(
                    material_id=row.material_id,
                    classroom_id=classroom_id,
                    position=position,
                    locator=chunk["locator"],
                    text=chunk["text"],
                )
            )
        s.commit()
        return material_doc(row)


def material_doc(row: MaterialRow) -> dict[str, Any]:
    doc = _doc(row, "outline_json")
    doc["outline"] = json.loads(row.outline_json or "[]")
    doc["semantic_search"] = bool(row.embed_model)
    return doc


def list_materials(classroom_id: str) -> list[dict[str, Any]]:
    with read_session() as s:
        rows = s.scalars(select(MaterialRow).where(MaterialRow.classroom_id == classroom_id).order_by(MaterialRow.created_at.desc()))
        return [material_doc(row) for row in rows]


def get_material(material_id: str) -> dict[str, Any] | None:
    with read_session() as s:
        row = s.get(MaterialRow, material_id)
        return material_doc(row) if row else None


def material_chunks(classroom_id: str, material_id: str | None = None) -> list[dict[str, Any]]:
    """Chunks of one classroom only. The classroom filter is what isolates schools."""
    with read_session() as s:
        query = (
            select(MaterialChunkRow, MaterialRow.title, MaterialRow.embed_model)
            .join(MaterialRow, MaterialRow.material_id == MaterialChunkRow.material_id)
            .where(MaterialChunkRow.classroom_id == classroom_id)
            .order_by(MaterialChunkRow.material_id, MaterialChunkRow.position)
        )
        if material_id:
            query = query.where(MaterialChunkRow.material_id == material_id)
        return [{**_doc(row), "title": title, "embed_model": model} for row, title, model in s.execute(query)]


def save_embeddings(material_id: str, model: str, vectors: dict[int, bytes], dims: int) -> None:
    with open_session() as s:
        material = s.get(MaterialRow, material_id)
        if material is None:
            return
        for row in s.scalars(select(MaterialChunkRow).where(MaterialChunkRow.material_id == material_id)):
            if row.id in vectors:
                row.embedding = vectors[row.id]
                row.dims = dims
        material.embed_model = model
        s.commit()


def delete_material(material_id: str) -> None:
    """Remove a document, its passages, and the AI notes that quote it."""
    with open_session() as s:
        row = s.get(MaterialRow, material_id)
        if row is None:
            return
        s.execute(delete(InsightRow).where(InsightRow.classroom_id == row.classroom_id, InsightRow.sources_json.contains(material_id)))
        s.execute(delete(MaterialChunkRow).where(MaterialChunkRow.material_id == material_id))
        s.execute(delete(MaterialRow).where(MaterialRow.material_id == material_id))
        s.commit()


# --- insights


def insight_doc(row: InsightRow) -> dict[str, Any]:
    doc = _doc(row, "payload_json", "sources_json", "request_json")
    doc["payload"] = json.loads(row.payload_json) if row.payload_json else None
    doc["sources"] = json.loads(row.sources_json) if row.sources_json else []
    doc["request"] = json.loads(row.request_json) if row.request_json else {}
    return doc


def create_insight(**fields: Any) -> dict[str, Any]:
    with open_session() as s:
        row = InsightRow(insight_id=new_id(), **fields)
        s.add(row)
        s.commit()
        return insight_doc(row)


def update_insight(insight_id: str, **fields: Any) -> dict[str, Any] | None:
    with open_session() as s:
        row = s.get(InsightRow, insight_id)
        if row is None:  # deleted while it was running
            return None
        for key, value in fields.items():
            setattr(row, key, value)
        row.updated_at = _now()
        s.commit()
        return insight_doc(row)


def get_insight(insight_id: str) -> dict[str, Any] | None:
    with read_session() as s:
        row = s.get(InsightRow, insight_id)
        return insight_doc(row) if row else None


def list_insights(scope_type: str, scope_id: str, limit: int = 20) -> list[dict[str, Any]]:
    with read_session() as s:
        rows = s.scalars(
            select(InsightRow)
            .where(InsightRow.scope_type == scope_type, InsightRow.scope_id == scope_id)
            .order_by(InsightRow.created_at.desc())
            .limit(limit)
        )
        return [insight_doc(row) for row in rows]


def delete_insight(insight_id: str) -> None:
    with open_session() as s:
        s.execute(delete(InsightRow).where(InsightRow.insight_id == insight_id))
        s.commit()


# --- schools


def create_school(name: str, user_id: str | None) -> dict[str, Any]:
    with open_session() as s:
        row = SchoolRow(school_id=new_id(), name=name, created_by=user_id)
        s.add(row)
        s.flush()
        if user_id:
            s.add(SchoolMemberRow(school_id=row.school_id, user_id=user_id, role="school_admin"))
        s.commit()
        return _doc(row)


def list_schools(user_id: str | None, *, everything: bool) -> list[dict[str, Any]]:
    with read_session() as s:
        if everything:
            return [{**_doc(row), "my_role": "school_admin"} for row in s.scalars(select(SchoolRow).order_by(SchoolRow.name))]
        rows = s.execute(
            select(SchoolRow, SchoolMemberRow.role)
            .join(SchoolMemberRow, SchoolMemberRow.school_id == SchoolRow.school_id)
            .where(SchoolMemberRow.user_id == user_id)
            .order_by(SchoolRow.name)
        )
        return [{**_doc(row), "my_role": role} for row, role in rows]


def school_classroom_ids(school_id: str) -> list[str]:
    with read_session() as s:
        return list(s.scalars(select(SchoolClassroomRow.classroom_id).where(SchoolClassroomRow.school_id == school_id)))


def link_classroom(school_id: str, classroom_id: str) -> bool:
    """False when the classroom already belongs to another school."""
    with open_session() as s:
        row = s.get(SchoolClassroomRow, classroom_id)
        if row is None:
            s.add(SchoolClassroomRow(classroom_id=classroom_id, school_id=school_id))
            s.commit()
            return True
        return row.school_id == school_id


def unlink_classroom(classroom_id: str) -> None:
    with open_session() as s:
        s.execute(delete(SchoolClassroomRow).where(SchoolClassroomRow.classroom_id == classroom_id))
        s.commit()


def set_school_member(school_id: str, user_id: str, role: str | None) -> None:
    with open_session() as s:
        s.execute(delete(SchoolMemberRow).where(SchoolMemberRow.school_id == school_id, SchoolMemberRow.user_id == user_id))
        if role:
            s.add(SchoolMemberRow(school_id=school_id, user_id=user_id, role=role))
        s.commit()


def school_members(school_id: str) -> list[dict[str, Any]]:
    with read_session() as s:
        rows = s.execute(
            select(SchoolMemberRow, db.ProfileRow.email, db.ProfileRow.display_name)
            .join(db.ProfileRow, db.ProfileRow.user_id == SchoolMemberRow.user_id, isouter=True)
            .where(SchoolMemberRow.school_id == school_id)
        )
        return [{**_doc(row), "email": email, "display_name": name} for row, email, name in rows]


def find_profile_by_email(email: str) -> dict[str, Any] | None:
    with read_session() as s:
        row = s.scalars(select(db.ProfileRow).where(func.lower(db.ProfileRow.email) == email.strip().lower())).first()
        return {"user_id": row.user_id, "email": row.email, "display_name": row.display_name, "role": row.role} if row else None
