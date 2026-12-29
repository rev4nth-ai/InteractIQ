"""Tests, quizzes, and marks, with a record of every mark that was changed."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, Uuid, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from classroom_analytics.api.db import Base, ProfileRow, _now, read_session
from classroom_analytics.api.learning_db import (
    AssessmentItemRow,
    AssessmentRow,
    AssessmentScoreRow,
    InsightRow,
    StudentRow,
    _doc,
    new_id,
    open_session,
)
from classroom_analytics.pipeline.marksheet import name_key, topic_key


class QuizKeyRow(Base):
    __tablename__ = "quiz_item_keys"
    item_id: Mapped[str] = mapped_column(ForeignKey("assessment_items.item_id", ondelete="CASCADE"), primary_key=True)
    options_json: Mapped[str] = mapped_column(Text)
    correct_index: Mapped[int] = mapped_column(Integer)


class MarkChangeRow(Base):
    __tablename__ = "mark_changes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessment_id: Mapped[str] = mapped_column(String(64), index=True)
    item_id: Mapped[str] = mapped_column(String(64))
    student_id: Mapped[str] = mapped_column(String(64), index=True)
    old_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    new_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def add_students(classroom_id: str, rows: list[dict[str, Any]]) -> list[str]:
    """Create the rows that have no ``student_id`` yet. Returns one id per row."""
    ids = []
    with open_session() as s:
        for row in rows:
            if row.get("student_id"):
                known = s.get(StudentRow, row["student_id"])
                if known is not None and not known.external_ref and row.get("external_ref"):
                    known.external_ref = row["external_ref"]
                ids.append(row["student_id"])
                continue
            student = StudentRow(
                student_id=new_id(), classroom_id=classroom_id, display_name=row["display_name"], external_ref=row.get("external_ref")
            )
            s.add(student)
            ids.append(student.student_id)
        s.commit()
    return ids


def find_same_test(classroom_id: str, title: str, held_on: date) -> dict[str, Any] | None:
    """A test with this title and date that was already saved, with its items."""
    with read_session() as s:
        for row in s.scalars(select(AssessmentRow).where(AssessmentRow.classroom_id == classroom_id, AssessmentRow.held_on == held_on)):
            if name_key(row.title) == name_key(title):
                items = s.scalars(select(AssessmentItemRow).where(AssessmentItemRow.assessment_id == row.assessment_id).order_by(AssessmentItemRow.position))
                return {**_doc(row), "items": [_doc(item) for item in items]}
    return None


def same_columns(items: list[dict[str, Any]], saved: list[dict[str, Any]]) -> bool:
    return [(topic_key(i["topic"]), float(i["max_marks"])) for i in items] == [(topic_key(i["topic"]), float(i["max_marks"])) for i in saved]


def save_test(
    classroom_id: str,
    *,
    title: str,
    kind: str,
    held_on: date,
    items: list[dict[str, Any]],
    results: list[dict[str, Any]],
    created_by: str | None,
) -> dict[str, Any]:
    """Store a new test in one transaction. Each result has ``student_id``, ``marks``, and optional ``answers``."""
    with open_session() as s:
        test = AssessmentRow(assessment_id=new_id(), classroom_id=classroom_id, title=title, kind=kind, held_on=held_on, created_by=created_by)
        s.add(test)
        s.flush()
        rows = [
            AssessmentItemRow(
                item_id=new_id(), assessment_id=test.assessment_id, position=position,
                topic=item["topic"], prompt=item.get("prompt"), max_marks=item["max_marks"],
            )
            for position, item in enumerate(items)
        ]
        s.add_all(rows)
        s.flush()
        for row, item in zip(rows, items):
            if item.get("options"):
                s.add(QuizKeyRow(item_id=row.item_id, options_json=json.dumps(item["options"]), correct_index=item["correct_index"]))
        saved = 0
        for result in results:
            answers = result.get("answers") or []
            for index, (row, value) in enumerate(zip(rows, result["marks"])):
                if value is not None:
                    answer = (answers[index] or None) if index < len(answers) else None
                    s.add(AssessmentScoreRow(item_id=row.item_id, student_id=result["student_id"], marks=value, answer=answer))
                    saved += 1
        s.commit()
        return {**_doc(test), "items": len(rows), "marks_saved": saved}


def change_marks(
    assessment_id: str, changes: list[dict[str, Any]], *, reason: str, changed_by: str | None, dry_run: bool = False
) -> dict[str, Any]:
    """
    Set marks. A mark that already existed is recorded with its old value and the reason.

    Each change has ``student_id``, ``item_id``, ``marks`` (None removes the mark), and an
    optional ``answer``. With ``dry_run`` nothing is saved and the differences are returned.
    """
    added, differences = 0, []
    with open_session() as s:
        for change in changes:
            key = {"item_id": change["item_id"], "student_id": change["student_id"]}
            row = s.get(AssessmentScoreRow, key)
            new = change["marks"]
            if row is None:
                if new is not None:
                    s.add(AssessmentScoreRow(**key, marks=new, answer=change.get("answer")))
                    added += 1
                continue
            old, answer_changed = row.marks, change.get("answer") not in {None, row.answer}
            if old == new and not answer_changed:
                continue
            if old != new:
                differences.append({**key, "old_marks": old, "new_marks": new})
                s.add(MarkChangeRow(assessment_id=assessment_id, **key, old_marks=old, new_marks=new, reason=reason, changed_by=changed_by))
            if new is None:
                s.delete(row)
            else:
                row.marks = new
                row.answer = change.get("answer") or row.answer
        if dry_run:
            s.rollback()
        else:
            s.commit()
    return {"marks_added": added, "marks_changed": len(differences), "differences": differences}


def test_detail(assessment_id: str) -> dict[str, Any] | None:
    """One test with its questions, every mark, and the history of changes."""
    with read_session() as s:
        test = s.get(AssessmentRow, assessment_id)
        if test is None:
            return None
        items = list(s.scalars(select(AssessmentItemRow).where(AssessmentItemRow.assessment_id == assessment_id).order_by(AssessmentItemRow.position)))
        ids = [item.item_id for item in items]
        keys = {k.item_id: k for k in s.scalars(select(QuizKeyRow).where(QuizKeyRow.item_id.in_(ids)))} if ids else {}
        scores = list(s.scalars(select(AssessmentScoreRow).where(AssessmentScoreRow.item_id.in_(ids)))) if ids else []
        students = list(s.scalars(select(StudentRow).where(StudentRow.classroom_id == test.classroom_id)))
        marks: dict[str, dict[str, Any]] = {student.student_id: {} for student in students}
        for score in scores:
            marks.setdefault(score.student_id, {})[score.item_id] = {"marks": score.marks, "answer": score.answer}
        history = s.execute(
            select(MarkChangeRow, StudentRow.display_name, ProfileRow.email)
            .join(StudentRow, StudentRow.student_id == MarkChangeRow.student_id, isouter=True)
            .join(ProfileRow, ProfileRow.user_id == MarkChangeRow.changed_by, isouter=True)
            .where(MarkChangeRow.assessment_id == assessment_id)
            .order_by(MarkChangeRow.id.desc())
            .limit(200)
        )
        return {
            **_doc(test),
            "items": [
                {**_doc(item), "options": json.loads(keys[item.item_id].options_json), "correct_index": keys[item.item_id].correct_index}
                if item.item_id in keys
                else _doc(item)
                for item in items
            ],
            "students": sorted(
                ({"student_id": st.student_id, "display_name": st.display_name, "external_ref": st.external_ref, "marks": marks[st.student_id]} for st in students),
                key=lambda row: row["display_name"].casefold(),
            ),
            "history": [{**_doc(row), "display_name": name, "changed_by_email": email} for row, name, email in history],
        }


def merge_students(keep_id: str, remove_id: str) -> int | None:
    """Move every mark to one student and remove the other. None when both have a mark for the same question."""
    with open_session() as s:
        moving = list(s.scalars(select(AssessmentScoreRow).where(AssessmentScoreRow.student_id == remove_id)))
        if any(s.get(AssessmentScoreRow, {"item_id": row.item_id, "student_id": keep_id}) for row in moving):
            return None
        for row in moving:
            s.add(AssessmentScoreRow(item_id=row.item_id, student_id=keep_id, marks=row.marks, answer=row.answer))
            s.delete(row)
        for change in s.scalars(select(MarkChangeRow).where(MarkChangeRow.student_id == remove_id)):
            change.student_id = keep_id
        s.execute(delete(InsightRow).where(InsightRow.scope_type == "student", InsightRow.scope_id == remove_id))
        s.flush()
        s.execute(delete(StudentRow).where(StudentRow.student_id == remove_id))
        s.commit()
        return len(moving)


def rename_student(student_id: str, display_name: str, external_ref: str | None) -> dict[str, Any]:
    with open_session() as s:
        row = s.get(StudentRow, student_id)
        assert row is not None
        row.display_name, row.external_ref = display_name, external_ref
        s.commit()
        return _doc(row)
