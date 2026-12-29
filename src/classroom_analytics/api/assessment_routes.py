"""Students, tests, quizzes, and marks of one classroom."""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from classroom_analytics.api import accounts_db
from classroom_analytics.api import assessments_db as tests
from classroom_analytics.api import learning_db as store
from classroom_analytics.api.access import current_user
from classroom_analytics.api.learning_routes import _classroom, _student, _user_id
from classroom_analytics.pipeline import learning, marksheet
from classroom_analytics.pipeline.marksheet import MAX_ITEMS, MAX_ROWS, name_key

router = APIRouter(prefix="/api")
CsvText = Annotated[str, Field(min_length=1, max_length=500_000)]
Mark = Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]
# Answers to "is this the same student?": the name in the file, then a student id or None for a new student.
SameAs = Annotated[dict[str, str | None], Field(max_length=MAX_ROWS)]


# --- students


class StudentBody(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    external_ref: str | None = Field(default=None, max_length=80)


class StudentListBody(BaseModel):
    text: CsvText
    same_as: SameAs = Field(default_factory=dict)


class MergeBody(BaseModel):
    into_student_id: str = Field(max_length=64)


def _named(body: StudentBody, classroom_id: str, *, besides: str | None = None) -> tuple[str, str | None]:
    name, ref = marksheet.tidy(body.display_name), marksheet.tidy(body.external_ref) or None
    if not name:
        raise HTTPException(status_code=422, detail="Enter a student name.")
    for other in store.list_students(classroom_id):
        if other["student_id"] == besides:
            continue
        if ref and (other["external_ref"] or "").casefold() == ref.casefold():
            raise HTTPException(status_code=409, detail=f"Ref {ref} already belongs to {other['display_name']}.")
        if name_key(other["display_name"]) == name_key(name) and not (ref and other["external_ref"]):
            raise HTTPException(status_code=409, detail=f"{other['display_name']} is already in this class. Give both a ref to tell them apart.")
    return name, ref


@router.get("/classrooms/{classroom_id}/students")
def get_students(classroom_id: str) -> dict:
    _classroom(classroom_id)
    data = store.assessment_data(classroom_id)
    rows = []
    for student in store.list_students(classroom_id):
        progress = learning.student_progress(student["student_id"], *data)
        rows.append({**student, **{k: progress[k] for k in ("overall_pct", "change_pct", "needs_support")}, "assessments": len(progress["assessments"])})
    return {"students": rows}


@router.post("/classrooms/{classroom_id}/students")
def post_student(classroom_id: str, body: StudentBody) -> dict:
    _classroom(classroom_id, edit=True)
    return store.add_student(classroom_id, *_named(body, classroom_id))


@router.post("/classrooms/{classroom_id}/students/import")
def import_students(classroom_id: str, body: StudentListBody) -> dict:
    """Add a class list: one name on each line, with an optional ref after a comma."""
    _classroom(classroom_id, edit=True)
    rows, errors = marksheet.read_names(body.text)
    ready, undecided, more_errors = _match(classroom_id, rows, body.same_as)
    if errors or more_errors:
        raise HTTPException(status_code=422, detail=marksheet.explain([*errors, *more_errors]))
    if undecided:
        return {"saved": False, "similar": undecided}
    new = sum(1 for row in ready if not row["student_id"])
    tests.add_students(classroom_id, ready)
    return {"saved": True, "added": new, "already_there": len(ready) - new, "similar": []}


@router.get("/students/{student_id}")
def get_student_progress(student_id: str) -> dict:
    student = _student(student_id)
    progress = learning.student_progress(student_id, *store.assessment_data(student["classroom_id"]))
    return {"student": student, "progress": progress}


@router.post("/students/{student_id}")
def edit_student(student_id: str, body: StudentBody) -> dict:
    row = _student(student_id, edit=True)
    return tests.rename_student(student_id, *_named(body, row["classroom_id"], besides=student_id))


@router.post("/students/{student_id}/merge")
def merge_student(student_id: str, body: MergeBody) -> dict:
    """Join two entries of one child. Marks move to the entry that stays."""
    row = _student(student_id, edit=True)
    keep = _student(body.into_student_id, edit=True)
    if keep["classroom_id"] != row["classroom_id"] or keep["student_id"] == student_id:
        raise HTTPException(status_code=422, detail="Choose another student of the same class.")
    moved = tests.merge_students(keep["student_id"], student_id)
    if moved is None:
        raise HTTPException(status_code=409, detail="Both have a mark for the same question, so they look like two different students.")
    accounts_db.record(current_user(), "merge_students", "student", keep["student_id"], row["classroom_id"])
    return {"merged": True, "marks_moved": moved}


@router.delete("/students/{student_id}")
def remove_student(student_id: str) -> dict:
    row = _student(student_id, edit=True)
    store.delete_student(student_id)
    accounts_db.record(current_user(), "delete_student", "student", student_id, row["classroom_id"])
    return {"deleted": True}


# --- tests and marks


class ItemBody(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    prompt: str | None = Field(default=None, max_length=1000)
    max_marks: float = Field(gt=0, le=1000)


class ResultBody(BaseModel):
    student_id: str = Field(max_length=64)
    marks: list[Mark | None] = Field(max_length=MAX_ITEMS)
    answers: list[Annotated[str, Field(max_length=2000)] | None] = Field(default_factory=list, max_length=MAX_ITEMS)


class TestBody(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    kind: Literal["quiz", "exam", "marksheet"] = "quiz"
    held_on: date
    csv_text: CsvText | None = None
    items: list[ItemBody] = Field(default_factory=list, max_length=MAX_ITEMS)
    results: list[ResultBody] = Field(default_factory=list, max_length=MAX_ROWS)
    same_as: SameAs = Field(default_factory=dict)
    # A second test with the same title and date is refused unless the teacher decides.
    on_duplicate: Literal["refuse", "replace", "add"] = "refuse"
    reason: str = Field(default="", max_length=300)


class MarkChange(BaseModel):
    student_id: str = Field(max_length=64)
    item_id: str = Field(max_length=64)
    marks: Mark | None


class MarksBody(BaseModel):
    changes: list[MarkChange] = Field(min_length=1, max_length=2000)
    reason: str = Field(default="", max_length=300)


class QuizItemBody(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=3, max_length=1000)
    options: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(min_length=2, max_length=6)
    correct_index: int = Field(ge=0, le=5)
    max_marks: float = Field(default=1, gt=0, le=100)

    @model_validator(mode="after")
    def answerable(self) -> "QuizItemBody":
        if self.correct_index >= len(self.options):
            raise ValueError("choose which option is correct")
        if len({name_key(option) for option in self.options}) < len(self.options):
            raise ValueError("two options are the same")
        return self


class QuizBody(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    held_on: date
    items: list[QuizItemBody] = Field(min_length=1, max_length=50)


class ResponseBody(BaseModel):
    student_id: str = Field(max_length=64)
    answers: list[Annotated[int, Field(ge=0, le=5)] | None] = Field(max_length=50)


class ResponsesBody(BaseModel):
    responses: list[ResponseBody] = Field(default_factory=list, max_length=MAX_ROWS)
    csv_text: CsvText | None = None
    same_as: SameAs = Field(default_factory=dict)
    reason: str = Field(default="", max_length=300)


def _match(classroom_id: str, rows: list[dict[str, Any]], same_as: dict[str, str | None]) -> tuple[list[dict], list[dict], list[str]]:
    """Rows with their student ids, the similar names nobody decided about, and errors."""
    existing = store.list_students(classroom_id)
    known = {student["student_id"] for student in existing}
    decided = {name_key(name): student_id for name, student_id in same_as.items()}
    matches, errors = marksheet.match_students(rows, existing)
    undecided = []
    ready = []
    for row, match in zip(rows, matches):
        student_id = match["student_id"]
        key = name_key(row["display_name"])
        if match["status"] == "similar" and key in decided:
            student_id = decided[key]
            if student_id is not None and student_id not in known:
                errors.append(f"Row {row['row']}: that student is not in this class.")
        elif match["status"] == "similar":
            undecided.append(match)
        ready.append({**row, "student_id": student_id})
    chosen = [row["student_id"] for row in ready if row["student_id"]]
    if len(chosen) != len(set(chosen)) and not errors:
        errors.append("Two rows were matched to the same student.")
    return ready, undecided, errors


def _known_topics(classroom_id: str) -> list[str]:
    return list(dict.fromkeys(marksheet.tidy(item["topic"]) for item in store.assessment_data(classroom_id)[1]))


def _not_in_the_future(held_on: date) -> None:
    if held_on > date.today() + timedelta(days=1):  # one day of slack for time zones
        raise HTTPException(status_code=422, detail="The test date is in the future.")


def _duplicate_message(test: dict[str, Any]) -> str:
    return f'"{test["title"]}" on {test["held_on"]} is already saved. Replace its marks, or give this one another title.'


def _by_column(sheet: dict[str, Any], ready: list[dict[str, Any]], saved: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"student_id": row["student_id"], "item_id": item["item_id"], "marks": value}
        for row in ready
        for item, value in zip(saved, row["marks"])
        if value is not None and row["student_id"]
    ]


@router.post("/classrooms/{classroom_id}/assessments/check")
def check_marks(classroom_id: str, body: TestBody) -> dict:
    """Everything that would happen if these marks were saved. Saves nothing."""
    _classroom(classroom_id, edit=True)
    sheet = marksheet.read_marksheet(body.csv_text or "")
    items = marksheet.match_topics(sheet["items"], _known_topics(classroom_id))
    ready, undecided, errors = _match(classroom_id, sheet["students"], body.same_as)
    warnings = list(sheet["warnings"])
    for item in items:
        if item["similar_to"]:
            warnings.append(f'"{item["topic"]}" looks like the topic "{item["similar_to"]}". Use one spelling, or their results stay apart.')
    same = tests.find_same_test(classroom_id, body.title, body.held_on)
    changes: list[dict[str, Any]] = []
    if same and tests.same_columns(items, same["items"]):
        names = {row["student_id"]: row["display_name"] for row in ready}
        topics = {item["item_id"]: item["topic"] for item in same["items"]}
        found = tests.change_marks(same["assessment_id"], _by_column(sheet, ready, same["items"]), reason="check", changed_by=None, dry_run=True)
        changes = [
            {"student": names[d["student_id"]], "topic": topics[d["item_id"]], "old_marks": d["old_marks"], "new_marks": d["new_marks"]}
            for d in found["differences"]
        ]
    return {
        "errors": [*sheet["errors"], *errors][: marksheet.MAX_PROBLEMS],
        "warnings": warnings,
        "items": items,
        "students": len(ready),
        "new_students": [r["display_name"] for r in ready if not r["student_id"] and r["display_name"] not in {u["display_name"] for u in undecided}],
        "similar": undecided,
        "marks": sum(value is not None for row in ready for value in row["marks"]),
        "duplicate": {"title": same["title"], "held_on": same["held_on"], "can_replace": tests.same_columns(items, same["items"]), "changes": changes} if same else None,
    }


@router.post("/classrooms/{classroom_id}/assessments")
def post_assessment(classroom_id: str, body: TestBody) -> dict:
    _classroom(classroom_id, edit=True)
    _not_in_the_future(body.held_on)
    try:
        sheet = marksheet.parse_marksheet(body.csv_text) if body.csv_text else _sheet_from_results(classroom_id, body)
    except marksheet.MarksheetError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    items = marksheet.match_topics(sheet["items"], _known_topics(classroom_id))
    if body.csv_text:
        ready, undecided, errors = _match(classroom_id, sheet["students"], body.same_as)
        if errors:
            raise HTTPException(status_code=422, detail=marksheet.explain(errors))
        if undecided:
            first = undecided[0]
            raise HTTPException(
                status_code=409,
                detail=f"{first['display_name']} looks like {first['similar_to']['display_name']}. Say whether they are the same student.",
            )
    else:
        ready = sheet["students"]
    title = marksheet.tidy(body.title)
    same = tests.find_same_test(classroom_id, title, body.held_on)
    if same and body.on_duplicate == "refuse":
        raise HTTPException(status_code=409, detail=_duplicate_message(same))
    if same and body.on_duplicate == "replace" and not tests.same_columns(items, same["items"]):
        raise HTTPException(status_code=422, detail="The saved test has other columns. Delete it, or give this one another title.")
    added = sum(1 for row in ready if not row["student_id"])
    for row, student_id in zip(ready, tests.add_students(classroom_id, ready)):
        row["student_id"] = student_id
    if same and body.on_duplicate == "replace":
        reason = body.reason.strip() or "The marks were uploaded again"
        done = tests.change_marks(same["assessment_id"], _by_column(sheet, ready, same["items"]), reason=reason, changed_by=_user_id())
        accounts_db.record(current_user(), "replace_marks", "assessment", same["assessment_id"], classroom_id)
        return {"assessment_id": same["assessment_id"], "replaced": True, "students_added": added, "marks_saved": done["marks_added"], "marks_changed": done["marks_changed"]}
    saved = tests.save_test(classroom_id, title=title, kind=body.kind, held_on=body.held_on, items=items, results=ready, created_by=_user_id())
    return {**saved, "replaced": False, "students_added": added, "marks_changed": 0}


def _sheet_from_results(classroom_id: str, body: TestBody) -> dict[str, Any]:
    if not body.items:
        raise marksheet.MarksheetError("Add at least one question or topic.")
    known = {s["student_id"]: s for s in store.list_students(classroom_id)}
    students = []
    for result in body.results:
        student = known.pop(result.student_id, None)
        if student is None:
            raise marksheet.MarksheetError("A result names a student who is not in this classroom, or names one twice.")
        if len(result.marks) != len(body.items):
            raise marksheet.MarksheetError(f"{student['display_name']} needs one mark, or a blank, for each question.")
        for item, value in zip(body.items, result.marks):
            if value is not None and not 0 <= value <= item.max_marks:
                raise marksheet.MarksheetError(f"{student['display_name']}: {item.topic} must be from 0 to {item.max_marks:g}.")
        students.append({**student, "marks": result.marks, "answers": result.answers})
    return {"items": [i.model_dump() for i in body.items], "students": students}


@router.get("/classrooms/{classroom_id}/assessments")
def get_assessments(classroom_id: str) -> dict:
    _classroom(classroom_id)
    assessments, items, scores = store.assessment_data(classroom_id)
    marked: dict[str, set[str]] = {}
    for score in scores:
        marked.setdefault(score["item_id"], set()).add(score["student_id"])
    rows = []
    for assessment in sorted(assessments, key=lambda a: (a["held_on"], a["created_at"]), reverse=True):
        own = sorted((i for i in items if i["assessment_id"] == assessment["assessment_id"]), key=lambda i: i["position"])
        rows.append({**assessment, "items": own, "students_marked": len(set().union(*(marked.get(i["item_id"], set()) for i in own)))})
    return {"assessments": rows}


def _test(assessment_id: str, *, edit: bool = False) -> dict[str, Any]:
    row = store.get_assessment(assessment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    _classroom(row["classroom_id"], edit=edit)
    detail = tests.test_detail(assessment_id)
    assert detail is not None
    return detail


@router.get("/assessments/{assessment_id}")
def get_assessment(assessment_id: str) -> dict:
    detail = _test(assessment_id)
    return {**detail, "analysis": learning.item_analysis(detail["items"], detail["students"])}


@router.post("/assessments/{assessment_id}/marks")
def edit_marks(assessment_id: str, body: MarksBody) -> dict:
    """Correct marks. Changing one that exists needs a reason, which is kept with the old value."""
    detail = _test(assessment_id, edit=True)
    items = {item["item_id"]: item for item in detail["items"]}
    students = {student["student_id"]: student["display_name"] for student in detail["students"]}
    for change in body.changes:
        if change.item_id not in items or change.student_id not in students:
            raise HTTPException(status_code=422, detail="That question or student does not belong to this test.")
        if change.marks is not None and change.marks > items[change.item_id]["max_marks"]:
            limit = items[change.item_id]["max_marks"]
            raise HTTPException(status_code=422, detail=f"{students[change.student_id]}: {items[change.item_id]['topic']} must be from 0 to {limit:g}.")
    changes = [change.model_dump() for change in body.changes]
    reason = body.reason.strip()
    if len(reason) < 3 and tests.change_marks(assessment_id, changes, reason="check", changed_by=None, dry_run=True)["marks_changed"]:
        raise HTTPException(status_code=422, detail="Say why the mark is changed. The reason is kept with the old mark.")
    done = tests.change_marks(assessment_id, changes, reason=reason, changed_by=_user_id())
    if done["marks_changed"]:
        accounts_db.record(current_user(), "change_marks", "assessment", assessment_id, detail["classroom_id"])
    return {"marks_added": done["marks_added"], "marks_changed": done["marks_changed"]}


@router.delete("/assessments/{assessment_id}")
def remove_assessment(assessment_id: str) -> dict:
    row = store.get_assessment(assessment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    _classroom(row["classroom_id"], edit=True)
    store.delete_assessment(assessment_id)
    accounts_db.record(current_user(), "delete_assessment", "assessment", assessment_id, row["classroom_id"])
    return {"deleted": True}


# --- quizzes with an answer key


@router.post("/classrooms/{classroom_id}/quizzes")
def post_quiz(classroom_id: str, body: QuizBody) -> dict:
    """Save a multiple-choice quiz. Answers are entered later and marked from the key."""
    _classroom(classroom_id, edit=True)
    title = marksheet.tidy(body.title)
    if same := tests.find_same_test(classroom_id, title, body.held_on):
        raise HTTPException(status_code=409, detail=f'"{same["title"]}" on {same["held_on"]} is already saved. Choose another title.')
    items = marksheet.match_topics([item.model_dump() for item in body.items], _known_topics(classroom_id))
    return tests.save_test(classroom_id, title=title, kind="quiz", held_on=body.held_on, items=items, results=[], created_by=_user_id())


@router.post("/assessments/{assessment_id}/responses")
def post_responses(assessment_id: str, body: ResponsesBody) -> dict:
    """Mark answers from the key. A blank answer is not assessed and never removes an earlier one."""
    detail = _test(assessment_id, edit=True)
    items = detail["items"]
    if not items or not all(item.get("options") for item in items):
        raise HTTPException(status_code=409, detail="This test has no answer key. Enter its marks instead.")
    classroom_id = detail["classroom_id"]
    added = 0
    if body.csv_text:
        sheet = marksheet.read_answers(body.csv_text, [len(item["options"]) for item in items])
        ready, undecided, errors = _match(classroom_id, sheet["students"], body.same_as)
        if sheet["errors"] or errors:
            raise HTTPException(status_code=422, detail=marksheet.explain([*sheet["errors"], *errors]))
        if undecided:
            return {"saved": False, "similar": undecided}
        added = sum(1 for row in ready if not row["student_id"])
        rows = list(zip(tests.add_students(classroom_id, ready), (row["answers"] for row in ready)))
    else:
        known = {student["student_id"] for student in detail["students"]}
        rows = [(response.student_id, response.answers) for response in body.responses]
        if not rows or any(student_id not in known or len(answers) != len(items) for student_id, answers in rows):
            raise HTTPException(status_code=422, detail="Give one answer, or a blank, for each question and a student of this class.")
    changes = []
    for student_id, answers in rows:
        for item, answer in zip(items, answers):
            if answer is None:
                continue
            if answer >= len(item["options"]):
                raise HTTPException(status_code=422, detail="An answer names an option that does not exist.")
            changes.append({"student_id": student_id, "item_id": item["item_id"], "marks": item["max_marks"] if answer == item["correct_index"] else 0.0, "answer": str(answer)})
    done = tests.change_marks(assessment_id, changes, reason=body.reason.strip() or "The answers were entered again", changed_by=_user_id())
    if done["marks_changed"]:
        accounts_db.record(current_user(), "change_marks", "assessment", assessment_id, classroom_id)
    return {"saved": True, "similar": [], "students_added": added, "marks_added": done["marks_added"], "marks_changed": done["marks_changed"]}


# --- export


@router.get("/classrooms/{classroom_id}/progress.csv")
def export_progress(classroom_id: str) -> Response:
    _classroom(classroom_id)
    data = store.assessment_data(classroom_id)
    students = store.list_students(classroom_id)
    topics = [t["topic"] for t in learning.class_overview(students, *data)["topics"]]
    out = io.StringIO()
    out.write("\ufeff")  # without this mark Excel garbles accented names
    writer = csv.writer(out)
    writer.writerow(["Student", "Ref", "Overall %", *[_cell(f"{t} %") for t in topics]])
    for student in students:
        progress = learning.student_progress(student["student_id"], *data)
        by_topic = {marksheet.topic_key(t["topic"]): t["pct"] for t in progress["topics"]}
        writer.writerow(
            [_cell(student["display_name"]), _cell(student["external_ref"] or ""), _blank(progress["overall_pct"])]
            + [_blank(by_topic.get(marksheet.topic_key(t))) for t in topics]
        )
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="progress.csv"'})


def _cell(text: str) -> str:
    """Stop a spreadsheet from running a typed name as a formula."""
    return f"'{text}" if text[:1] in {"=", "+", "-", "@", "\t"} else text


def _blank(value: float | None) -> str | float:
    return "" if value is None else value
