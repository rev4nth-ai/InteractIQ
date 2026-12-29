"""Marks, quizzes, and class lists. Nothing is guessed and nothing changes silently."""

from __future__ import annotations

import pytest

from classroom_analytics.api import learning_db as store
from classroom_analytics.pipeline import marksheet
from tests.test_learning_platform import OTHER, OWNER, REVIEWER, _join, api, room  # noqa: F401 - fixtures


def _post(api, room: str, csv_text: str, title: str = "Test", day: str = "2026-11-02", **more):
    return api(OWNER, "POST", f"/classrooms/{room}/assessments", json={"title": title, "held_on": day, "csv_text": csv_text, **more})


def _check(api, room: str, csv_text: str, title: str = "Test", day: str = "2026-11-02", **more) -> dict:
    return api(OWNER, "POST", f"/classrooms/{room}/assessments/check", json={"title": title, "held_on": day, "csv_text": csv_text, **more}).json()


# --- reading a file


@pytest.mark.parametrize(
    ("text", "items", "marks"),
    [
        ("Student,Fractions/10\nAsha,7.5", [("Fractions", 10)], [7.5]),
        ("Name;Roll No;Algebra (20);Total\nAsha;1;12,5;12,5", [("Algebra", 20)], [12.5]),
        ("Pupil\tAlgebra out of 20\tRank\nAsha\t12\t1", [("Algebra", 20)], [12]),
        ("Student,Geometry %\nAsha,80%", [("Geometry", 100)], [80]),
        ("First name,Last name,Quiz\nMax marks,,10\nAsha,Rao,7/10", [("Quiz", 10)], [7]),
        ("Student,Ratio/4\nAsha,ab\nBen,2", [("Ratio", 4)], [None]),
        ("Student,Ratio/4\nAsha,A\nBen,2", [("Ratio", 4)], [None]),
        ("Student,Ratio/4\nAsha,0", [("Ratio", 4)], [0]),
    ],
)
def test_common_spreadsheet_formats_are_read(text: str, items: list, marks: list) -> None:
    sheet = marksheet.read_marksheet(text)
    assert sheet["errors"] == []
    assert [(i["topic"], i["max_marks"]) for i in sheet["items"]] == items
    assert sheet["students"][0]["marks"] == marks


def test_all_mistakes_are_reported_at_once() -> None:
    sheet = marksheet.read_marksheet("Student,Ratio/10\nAsha,11\n,4\nBen,x\nBen,3\nBen,4,9")
    assert len(sheet["errors"]) == 5
    assert "from 0 to 10" in sheet["errors"][0] and "no student name" in sheet["errors"][1]


@pytest.mark.parametrize(("text", "message"), [("Student,Maths/10\nAsha,B+\nBen,A", "letter grades"), ("Student,Maths/10\nJosÃ©,5", "garbled"), ("Student,Maths/10\nJos\ufffd,5", "garbled")])
def test_marks_are_never_guessed(text: str, message: str) -> None:
    assert message in marksheet.read_marksheet(text)["errors"][0]


# --- students


def test_adding_refs_later_does_not_duplicate_the_class(api, room: str) -> None:
    _post(api, room, "Student,Ratio/10\nAsha Rao,5\nBen,6")
    saved = _post(api, room, "Student,Ref,Ratio/10\nAsha  Rao,1,7\nBen,2,8", title="Second").json()
    assert saved["students_added"] == 0
    assert {(s["display_name"], s["external_ref"]) for s in store.list_students(room)} == {("Asha Rao", "1"), ("Ben", "2")}


def test_two_spellings_of_one_letter_are_one_student(api, room: str) -> None:
    _post(api, room, "Student,Ratio/10\nJos\u00e9,5")
    assert _post(api, room, "Student,Ratio/10\nJose\u0301,7", title="Second").json()["students_added"] == 0


def test_a_similar_name_is_a_question_for_the_teacher(api, room: str) -> None:
    _post(api, room, "Student,Ratio/10\nPriya Sharma,5")
    second = "Student,Ratio/10\nPriya Sharmaa,7"
    known = store.list_students(room)[0]
    assert _check(api, room, second, title="Second")["similar"][0]["similar_to"]["display_name"] == "Priya Sharma"
    refused = _post(api, room, second, title="Second")
    assert refused.status_code == 409 and "same student" in refused.json()["detail"]
    assert len(store.list_students(room)) == 1
    assert _post(api, room, second, title="Second", same_as={"Priya Sharmaa": known["student_id"]}).json()["students_added"] == 0
    assert _post(api, room, second, title="Third", same_as={"Priya Sharmaa": None}).json()["students_added"] == 1
    assert _post(api, room, "Student,Ratio/10\nAnjali Vermaa,1\nPriya Sharma ,2", title="Fourth", same_as={"x": "someone"}).status_code == 200


def test_a_ref_of_another_student_is_refused(api, room: str) -> None:
    _post(api, room, "Student,Ref,Ratio/10\nAsha,7,5")
    response = _post(api, room, "Student,Ref,Ratio/10\nRavi,7,5", title="Second")
    assert response.status_code == 422 and "belongs to Asha" in response.json()["detail"]


def test_a_class_list_is_added_once(api, room: str) -> None:
    path = f"/classrooms/{room}/students/import"
    assert api(OWNER, "POST", path, json={"text": "Name,Roll no\nAsha,1\nBen,2"}).json()["added"] == 2
    assert api(OWNER, "POST", path, json={"text": "Asha\nBen\nChen"}).json() == {"saved": True, "added": 1, "already_there": 2, "similar": []}
    assert api(OWNER, "POST", path, json={"text": "Asha\nasha"}).status_code == 422
    assert api(OWNER, "POST", f"/classrooms/{room}/students", json={"display_name": " chen "}).status_code == 409
    assert api(OTHER, "POST", path, json={"text": "X"}).status_code == 403


def test_two_entries_of_one_child_can_be_joined(api, room: str) -> None:
    _post(api, room, "Student,Ratio/10\nAsha,5\nBen,6")
    _post(api, room, "Student,Ratio/10\nAsha K,9", title="Second")
    ids = {s["display_name"]: s["student_id"] for s in store.list_students(room)}
    assert api(OWNER, "POST", f"/students/{ids['Ben']}/merge", json={"into_student_id": ids["Asha"]}).status_code == 409
    assert api(OWNER, "POST", f"/students/{ids['Asha K']}/merge", json={"into_student_id": ids["Asha"]}).json()["marks_moved"] == 1
    assert len(api(OWNER, "GET", f"/students/{ids['Asha']}").json()["progress"]["assessments"]) == 2
    assert api(OWNER, "GET", f"/students/{ids['Asha K']}").status_code == 404
    assert api(OWNER, "POST", f"/students/{ids['Asha']}", json={"display_name": "Asha Kumar", "external_ref": "4"}).json()["display_name"] == "Asha Kumar"


# --- topics and tests


def test_one_topic_keeps_one_spelling(api, room: str) -> None:
    _post(api, room, "Student,Fractions/10\nAsha,5")
    _post(api, room, "Student,fraction/10\nAsha,7", title="Second")
    assert [t["topic"] for t in api(OWNER, "GET", f"/classrooms/{room}/insights").json()["learning"]["topics"]] == ["Fractions"]
    assert any('looks like the topic "Fractions"' in w for w in _check(api, room, "Student,Fracions/10\nAsha,5", title="Third")["warnings"])


def test_the_same_test_is_not_saved_twice(api, room: str) -> None:
    first = _post(api, room, "Student,Ratio/10\nAsha,3\nBen,6").json()
    again = "Student,Ratio/10\nAsha,8\nBen,\nChen,4"
    assert _post(api, room, again).status_code == 409
    preview = _check(api, room, again)["duplicate"]
    assert preview["changes"] == [{"student": "Asha", "topic": "Ratio", "old_marks": 3, "new_marks": 8}]
    done = _post(api, room, again, on_duplicate="replace", reason="Asha's paper was marked again").json()
    assert (done["marks_changed"], done["marks_saved"], done["students_added"]) == (1, 1, 1)
    detail = api(OWNER, "GET", f"/assessments/{first['assessment_id']}").json()
    marks = {s["display_name"]: [m["marks"] for m in s["marks"].values()] for s in detail["students"]}
    assert marks == {"Asha": [8], "Ben": [6], "Chen": [4]}  # a blank cell never removes a mark
    [change] = detail["history"]
    assert (change["old_marks"], change["new_marks"], change["reason"], change["changed_by_email"]) == (3, 8, "Asha's paper was marked again", OWNER["email"])
    assert _post(api, room, "Student,Ratio/20\nAsha,8", on_duplicate="replace").status_code == 422
    assert _post(api, room, again, on_duplicate="add").status_code == 200


def test_checking_saves_nothing(api, room: str) -> None:
    _post(api, room, "Student,Ratio/10\nAsha,3")
    _check(api, room, "Student,Ratio/10\nAsha,8\nNew,4")
    assert len(store.list_students(room)) == 1
    assert store.assessment_data(room)[2][0]["marks"] == 3


def test_changing_a_mark_needs_a_reason(api, room: str) -> None:
    test = _post(api, room, "Student,Ratio/10\nAsha,3\nBen,").json()["assessment_id"]
    detail = api(OWNER, "GET", f"/assessments/{test}").json()
    item = detail["items"][0]["item_id"]
    asha, ben = (s["student_id"] for s in detail["students"])

    def change(student: str, marks, reason: str = "", user: dict = OWNER, item_id: str = item):
        body = {"changes": [{"student_id": student, "item_id": item_id, "marks": marks}], "reason": reason}
        return api(user, "POST", f"/assessments/{test}/marks", json=body)

    assert change(ben, 5).json() == {"marks_added": 1, "marks_changed": 0}  # a first mark is not a change
    assert change(asha, 4).status_code == 422
    assert change(asha, 11, "typing error").status_code == 422
    assert change(asha, 4, "typing error", item_id="other").status_code == 422
    assert change(asha, 4, "typing error", user=OTHER).status_code == 403
    assert change(asha, 4, "typing error").json()["marks_changed"] == 1
    assert change(asha, None, "wrong student").json()["marks_changed"] == 1
    history = api(OWNER, "GET", f"/assessments/{test}").json()["history"]
    assert [(h["old_marks"], h["new_marks"]) for h in history] == [(4, None), (3, 4)]


def test_marks_from_the_future_are_refused(api, room: str) -> None:
    assert _post(api, room, "Student,Ratio/10\nAsha,3", day="2999-01-01").status_code == 422


# --- quizzes


QUIZ = {
    "title": "Cells",
    "held_on": "2026-11-02",
    "items": [
        {"topic": "Cells", "prompt": "What makes energy in a cell?", "options": ["Nucleus", "Mitochondria", "Wall"], "correct_index": 1},
        {"topic": "Plants", "prompt": "What do leaves take in?", "options": ["Sugar", "Light"], "correct_index": 1, "max_marks": 2},
    ],
}


def test_a_quiz_is_marked_from_its_key(api, room: str) -> None:
    test = api(OWNER, "POST", f"/classrooms/{room}/quizzes", json=QUIZ).json()["assessment_id"]
    path = f"/assessments/{test}/responses"
    saved = api(OWNER, "POST", path, json={"csv_text": "Student,Q1,Q2\nAsha,B,B\nBen,A,b\nChen,A,\nDev,a,A"}).json()
    assert (saved["students_added"], saved["marks_added"]) == (4, 7)
    detail = api(OWNER, "GET", f"/assessments/{test}").json()
    assert [a["average_pct"] for a in detail["analysis"]] == [25.0, 66.7]
    assert detail["analysis"][0]["choices"] == [3, 1, 0]
    assert detail["analysis"][0]["common_wrong"] == {"option": 0, "text": "Nucleus", "count": 3, "of": 4}
    assert detail["analysis"][1]["common_wrong"] is None  # one wrong answer is not a pattern
    again = api(OWNER, "POST", path, json={"csv_text": "Student,Q1,Q2\nBen,B,"}).json()
    assert again["marks_changed"] == 1
    assert api(OWNER, "GET", f"/assessments/{test}").json()["history"][0]["new_marks"] == 1
    students = {s["display_name"]: s for s in api(OWNER, "GET", f"/classrooms/{room}/students").json()["students"]}
    assert students["Asha"]["overall_pct"] == 100.0


@pytest.mark.parametrize("text", ["Student,Q1\nAsha,B", "Student,Q1,Q2\nAsha,E,B", "Asha,B,B", "Student,Q1,Q2\n,B,B"])
def test_wrong_answer_sheets_save_nothing(api, room: str, text: str) -> None:
    test = api(OWNER, "POST", f"/classrooms/{room}/quizzes", json=QUIZ).json()["assessment_id"]
    assert api(OWNER, "POST", f"/assessments/{test}/responses", json={"csv_text": text}).status_code == 422
    assert store.list_students(room) == []


@pytest.mark.parametrize("change", [{"correct_index": 5}, {"options": ["Light", "light"]}, {"options": ["Light"]}])
def test_a_quiz_question_must_have_one_right_answer(api, room: str, change: dict) -> None:
    body = {**QUIZ, "items": [{**QUIZ["items"][1], **change}]}
    assert api(OWNER, "POST", f"/classrooms/{room}/quizzes", json=body).status_code == 422


def test_reviewers_read_tests_but_do_not_change_them(api, room: str) -> None:
    test = api(OWNER, "POST", f"/classrooms/{room}/quizzes", json=QUIZ).json()["assessment_id"]
    assert api(REVIEWER, "GET", f"/assessments/{test}").status_code == 403
    _join(api, OWNER, f"/classrooms/{room}", REVIEWER, "reviewer")
    assert api(REVIEWER, "GET", f"/assessments/{test}").status_code == 200
    assert api(REVIEWER, "POST", f"/assessments/{test}/responses", json={"csv_text": "Student,Q1,Q2\nAsha,A,A"}).status_code == 403
    assert api(REVIEWER, "DELETE", f"/assessments/{test}").status_code == 403


def test_deleting_a_test_removes_its_key_and_history(api, room: str) -> None:
    from classroom_analytics.api.assessments_db import MarkChangeRow, QuizKeyRow

    test = api(OWNER, "POST", f"/classrooms/{room}/quizzes", json=QUIZ).json()["assessment_id"]
    for answers in ("A,A", "B,B"):
        api(OWNER, "POST", f"/assessments/{test}/responses", json={"csv_text": f"Student,Q1,Q2\nAsha,{answers}"})
    assert api(OWNER, "DELETE", f"/assessments/{test}").status_code == 200
    with store.open_session() as handle:
        for model in (QuizKeyRow, MarkChangeRow, store.AssessmentScoreRow, store.AssessmentItemRow):
            assert handle.query(model).count() == 0, model.__tablename__


def test_exported_names_open_correctly_in_excel(api, room: str) -> None:
    _post(api, room, "Student,Ratio/10\nJosé,3")
    assert api(OWNER, "GET", f"/classrooms/{room}/progress.csv").content.startswith(b"\xef\xbb\xbfStudent")
