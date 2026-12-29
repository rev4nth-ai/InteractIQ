"""Students, marks, materials, local AI, schools, and their access rules. No model is loaded."""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from classroom_analytics.api import classrooms, db, insights, llm, materials, sessions, worker
from classroom_analytics.api import learning_db as store
from classroom_analytics.api.app import app
from classroom_analytics.pipeline import learning, teacher_insights

MIGRATIONS = Path(__file__).resolve().parents[1] / "db" / "migrations"
OWNER = {"user_id": "11111111-1111-1111-1111-111111111111", "email": "owner@example.com", "role": "teacher"}
OTHER = {"user_id": "22222222-2222-2222-2222-222222222222", "email": "other@example.com", "role": "teacher"}
REVIEWER = {"user_id": "33333333-3333-3333-3333-333333333333", "email": "rev@example.com", "role": "reviewer"}
HEAD = {"user_id": "44444444-4444-4444-4444-444444444444", "email": "head@example.com", "role": "teacher"}
PUPIL = {"user_id": "55555555-5555-5555-5555-555555555555", "email": "pupil@example.com", "role": "student"}
ADMIN = {"user_id": "66666666-6666-6666-6666-666666666666", "email": "admin@example.com", "role": "admin"}
CSV = "Student,Ref,Fractions/10,Fractions/10,Decimals/5\nAsha,1,9,8,1\nBen,2,4,,2\nChen,3,2,3,0\n"


@pytest.fixture()
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "1")
    for name in ("INTERACTIQ_DATABASE_URL", "SUPABASE_URL", "INTERACTIQ_LLM_MODEL", "INTERACTIQ_EMBED_MODEL", "INTERACTIQ_OLLAMA_URL"):
        monkeypatch.delenv(name, raising=False)
    # Other test files replace the job runner and leave their session marked as active.
    monkeypatch.setattr(worker, "_ACTIVE", set())
    users = {u["email"]: u for u in (OWNER, OTHER, REVIEWER, HEAD, PUPIL, ADMIN)}
    for user in users.values():
        db.upsert_profile({**user, "display_name": user["email"]})
    monkeypatch.setattr("classroom_analytics.api.app.authenticate_header", lambda header: dict(users[header]))
    client = TestClient(app)

    def call(user: dict, method: str, path: str, **kwargs):
        return client.request(method, f"/api{path}", headers={"Authorization": user["email"]}, **kwargs)

    return call


@pytest.fixture()
def room(api) -> str:
    return api(OWNER, "POST", "/classrooms", json={"name": "Year 8"}).json()["classroom_id"]


def _join(api, inviter: dict, place: str, user: dict, role: str) -> None:
    """Invite a person to a classroom or school, then accept as that person."""
    assert api(inviter, "POST", f"{place}/members", json={"email": user["email"], "role": role}).status_code == 200
    invitation = api(user, "GET", "/invitations").json()["invitations"][-1]
    assert api(user, "POST", f"/invitations/{invitation['invitation_id']}/accept").status_code == 200


def _marks(api, room: str, csv_text: str = CSV, day: str = "2026-11-02") -> dict:
    response = api(OWNER, "POST", f"/classrooms/{room}/assessments", json={"title": "Test", "held_on": day, "csv_text": csv_text})
    assert response.status_code == 200, response.text
    return response.json()


def _upload(api, room: str, name: str = "notes.txt", data: bytes | None = None, user: dict = OWNER):
    text = b"# Fractions\nA fraction has a numerator and a denominator. Equivalent fractions name the same amount."
    return api(user, "POST", f"/classrooms/{room}/materials", files={"file": (name, data if data is not None else text)})


# --- marks


def test_marks_become_progress_with_evidence_counts(api, room: str) -> None:
    saved = _marks(api, room)
    assert (saved["students_added"], saved["marks_saved"]) == (3, 8)
    students = {s["display_name"]: s for s in api(OWNER, "GET", f"/classrooms/{room}/students").json()["students"]}
    assert students["Asha"]["overall_pct"] == 72.0
    progress = api(OWNER, "GET", f"/students/{students['Ben']['student_id']}").json()["progress"]
    fractions = next(t for t in progress["topics"] if t["topic"] == "Fractions")
    # Ben missed the second fractions question. It is absent, not zero.
    assert (fractions["pct"], fractions["items_marked"], fractions["status"]) == (40.0, 1, "not_enough_evidence")


def test_later_marks_show_change_and_reuse_students(api, room: str) -> None:
    _marks(api, room)
    again = _marks(api, room, CSV.replace("Chen,3,2,3,0", "Chen,3,8,9,4"), "2026-12-02")
    assert again["students_added"] == 0
    students = {s["display_name"]: s for s in api(OWNER, "GET", f"/classrooms/{room}/students").json()["students"]}
    assert students["Chen"]["change_pct"] == 64.0


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Student,Fractions/10\nAsha,11", "from 0 to 10"),
        ("Student,Fractions/10\nAsha,ten", "from 0 to 10"),
        ("Student,Fractions/10\nAsha,nan", "from 0 to 10"),
        ("Student,Fractions\nAsha,5", "Topic/10"),
        ("Student,Fractions/99999\nAsha,5", "up to 1000"),
        ("Student,Fractions/10\nAsha,5\nasha,6", "repeats a student"),
        ("Student,Fractions/10\n,5", "no student name"),
        ("Fractions/10,Decimals/10\n4,5", "first column"),
        ("Student,Fractions/10", "at least one student"),
    ],
)
def test_a_wrong_marksheet_saves_nothing(api, room: str, text: str, message: str) -> None:
    response = api(OWNER, "POST", f"/classrooms/{room}/assessments", json={"title": "T", "held_on": "2026-11-02", "csv_text": text})
    assert response.status_code == 422
    assert message in response.json()["detail"]
    assert store.list_students(room) == []


def test_quiz_with_questions_and_answers(api, room: str) -> None:
    student = api(OWNER, "POST", f"/classrooms/{room}/students", json={"display_name": "Asha"}).json()
    body = {
        "title": "Quiz 1",
        "held_on": "2026-11-02",
        "items": [{"topic": "Fractions", "prompt": "What is 1/2 of 10?", "max_marks": 1}],
        "results": [{"student_id": student["student_id"], "marks": [1], "answers": ["5"]}],
    }
    assert api(OWNER, "POST", f"/classrooms/{room}/assessments", json=body).status_code == 200
    _, items, scores = store.assessment_data(room)
    assert (items[0]["prompt"], scores[0]["answer"]) == ("What is 1/2 of 10?", "5")
    body["results"][0]["student_id"] = "someone-else"
    assert api(OWNER, "POST", f"/classrooms/{room}/assessments", json=body).status_code == 422


def test_class_overview_needs_enough_students() -> None:
    assessments = [{"assessment_id": "a", "title": "T", "held_on": "2026-11-02"}]
    items = [{"item_id": "i", "assessment_id": "a", "topic": "Ratio", "max_marks": 10}]
    scores = [{"item_id": "i", "student_id": s, "marks": 3} for s in ("x", "y")]
    assert learning.class_overview([], assessments, items, scores)["topics"][0]["status"] == "not_enough_evidence"
    scores.append({"item_id": "i", "student_id": "z", "marks": 3})
    assert learning.class_overview([], assessments, items, scores)["topics_to_revise"] == ["Ratio"]


def test_teaching_a_topic_is_not_reported_as_understanding(api, room: str) -> None:
    _marks(api, room)
    segments = [{"text": "today we add fractions", "role": "teacher", "duration_s": 60}, {"text": "is that a fraction", "role": "student"}]
    overview = learning.class_overview(store.list_students(room), *store.assessment_data(room))
    row = next(r for r in learning.taught_and_understood(overview, [{"session_id": "s", "segments": segments}]) if r["topic"] == "Decimals")
    assert (row["taught_s"], row["demonstrated"]) == (0.0, "revise")


def test_export_neutralises_spreadsheet_formulas(api, room: str) -> None:
    _marks(api, room, "Student,Fractions/10\n=HYPERLINK(1),5\n")
    assert "'=HYPERLINK(1)" in api(OWNER, "GET", f"/classrooms/{room}/progress.csv").text


# --- access


READS = ["", "/insights", "/students", "/assessments", "/materials", "/members", "/progress.csv", "/materials/search?q=fractions"]


def test_other_teachers_and_students_see_nothing(api, room: str) -> None:
    _marks(api, room)
    student_id = store.list_students(room)[0]["student_id"]
    for user in (OTHER, PUPIL, REVIEWER):
        for path in READS:
            assert api(user, "GET", f"/classrooms/{room}{path}").status_code == 403, (user["role"], path)
        assert api(user, "GET", f"/students/{student_id}").status_code == 403
        assert api(user, "DELETE", f"/students/{student_id}").status_code == 403
        assert _upload(api, room, user=user).status_code == 403
        assert api(user, "GET", f"/ai/insights?scope_type=student&scope_id={student_id}").status_code == 403
        assert api(user, "GET", f"/ai/insights?scope_type=classroom&scope_id={room}").status_code == 403


def test_reviewer_can_read_but_not_change(api, room: str) -> None:
    assert api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": "REV@example.com", "role": "reviewer"}).status_code == 200
    assert api(REVIEWER, "GET", f"/classrooms/{room}/students").status_code == 403  # invited, not joined
    _join(api, OWNER, f"/classrooms/{room}", REVIEWER, "reviewer")
    assert api(REVIEWER, "GET", f"/classrooms/{room}/students").status_code == 200
    assert api(REVIEWER, "GET", f"/classrooms/{room}").json()["can_edit"] is False
    assert api(REVIEWER, "POST", f"/classrooms/{room}/students", json={"display_name": "X"}).status_code == 403
    assert api(REVIEWER, "POST", f"/classrooms/{room}/members", json={"email": "other@example.com"}).status_code == 403
    assert api(OWNER, "DELETE", f"/classrooms/{room}/members/{REVIEWER['user_id']}").status_code == 200
    assert api(REVIEWER, "GET", f"/classrooms/{room}/students").status_code == 403


def test_students_cannot_be_members_and_owner_stays(api, room: str) -> None:
    api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": PUPIL["email"]})
    invitation = api(PUPIL, "GET", "/invitations").json()["invitations"][0]["invitation_id"]
    assert api(PUPIL, "POST", f"/invitations/{invitation}/accept").status_code == 403
    assert api(PUPIL, "GET", f"/classrooms/{room}").status_code == 403
    assert api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": OWNER["email"], "role": "reviewer"}).status_code == 400
    assert api(OWNER, "DELETE", f"/classrooms/{room}/members/{OWNER['user_id']}").status_code == 400


def test_deleting_a_classroom_removes_everything_in_it(api, room: str) -> None:
    _marks(api, room)
    _upload(api, room)
    session_id = api(OWNER, "POST", "/sessions", json={"title": "S", "consent_recording": True, "classroom_id": room}).json()["session_id"]
    _join(api, OWNER, f"/classrooms/{room}", OTHER, "teacher")
    assert api(OTHER, "DELETE", f"/classrooms/{room}").status_code == 403
    assert api(OWNER, "DELETE", f"/classrooms/{room}").status_code == 409
    api(OWNER, "DELETE", f"/sessions/{session_id}")
    assert api(OWNER, "DELETE", f"/classrooms/{room}").status_code == 200
    assert api(OWNER, "GET", f"/classrooms/{room}").status_code == 404
    with store.open_session() as handle:
        for model in (store.StudentRow, store.AssessmentRow, store.AssessmentItemRow, store.AssessmentScoreRow, store.MaterialRow, store.MaterialChunkRow, db.ClassroomMemberRow):
            assert handle.query(model).count() == 0, model.__tablename__


def test_classrooms_survive_losing_the_local_file(api, room: str) -> None:
    classrooms._path().unlink()
    assert [c["classroom_id"] for c in api(OWNER, "GET", "/classrooms").json()["classrooms"]] == [room]
    assert api(OTHER, "GET", "/classrooms").json()["classrooms"] == []


def test_school_view_gives_totals_without_names_or_transcripts(api, room: str) -> None:
    _marks(api, room)
    assert api(OWNER, "POST", "/schools", json={"name": "North"}).status_code == 403
    school = api(ADMIN, "POST", "/schools", json={"name": "North"}).json()["school_id"]
    assert api(ADMIN, "POST", f"/schools/{school}/classrooms", json={"classroom_id": room}).status_code == 200
    assert api(HEAD, "GET", f"/schools/{school}").status_code == 404
    _join(api, ADMIN, f"/schools/{school}", HEAD, "coordinator")
    view = api(HEAD, "GET", f"/schools/{school}")
    assert view.status_code == 200
    assert view.json()["classrooms"][0]["students"] == 3
    assert "Asha" not in view.text
    assert view.json()["members"] == []
    assert api(HEAD, "GET", f"/classrooms/{room}/students").status_code == 403
    assert api(HEAD, "POST", f"/schools/{school}/members", json={"email": OTHER["email"]}).status_code == 403


def test_a_school_admin_cannot_add_someone_elses_classroom(api, room: str) -> None:
    school = api(ADMIN, "POST", "/schools", json={"name": "South"}).json()["school_id"]
    _join(api, ADMIN, f"/schools/{school}", HEAD, "school_admin")
    assert api(HEAD, "POST", f"/schools/{school}/classrooms", json={"classroom_id": room}).status_code == 403


# --- materials


def _pptx(*slides: tuple[str, str]) -> bytes:
    ns = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for number, (title, body) in enumerate(slides, start=1):
            shape = '<p:sp><p:nvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:txBody></p:sp>'
            xml = shape.format(ph='<p:ph type="title"/>', t=title) + shape.format(ph="", t=body)
            archive.writestr(f"ppt/slides/slide{number}.xml", f"<p:sld {ns}><p:cSld><p:spTree>{xml}</p:spTree></p:cSld></p:sld>")
    return out.getvalue()


def test_slides_keep_order_titles_and_slide_numbers() -> None:
    doc = materials.extract("deck.pptx", _pptx(*[(f"Topic {i}", f"Body text number {i} about decimals") for i in range(1, 12)]))
    assert doc["pages"][10][0] == "slide 11"
    assert "number 11" in doc["pages"][10][1]
    assert doc["outline"][:2] == ["Topic 1", "Topic 2"]


def test_pdf_pages_are_cited() -> None:
    out = io.BytesIO()
    canvas = Canvas(out)
    for text in ("Photosynthesis turns light into chemical energy.", "Respiration releases energy from glucose in cells."):
        canvas.drawString(72, 720, text)
        canvas.showPage()
    canvas.save()
    chunks = materials.chunk(materials.extract("bio.pdf", out.getvalue())["pages"])
    hits = materials.rank("respiration glucose", [{**c, "title": "Bio", "material_id": "m"} for c in chunks], None)
    assert (hits[0]["locator"], len(hits)) == ("p. 2", 1) or hits[0]["locator"] == "p. 2"


@pytest.mark.parametrize(
    ("name", "data", "status"),
    [("x.exe", b"MZ", 422), ("old.ppt", b"x", 422), ("empty.txt", b"", 422), ("bad.pdf", b"%PDF-broken", 422), ("bad.pptx", b"not a zip", 422)],
)
def test_unusable_documents_are_refused(api, room: str, name: str, data: bytes, status: int) -> None:
    assert _upload(api, room, name, data).status_code == status


def test_unpacked_size_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("classroom_analytics.api.documents.MAX_UNZIPPED", 100)
    with pytest.raises(materials.MaterialError, match="unpacked"):
        materials.extract("deck.pptx", _pptx(("T", "x" * 500)))


def test_search_stays_inside_one_classroom_and_deletion_is_complete(api, room: str) -> None:
    material = _upload(api, room).json()
    other = api(OWNER, "POST", "/classrooms", json={"name": "Year 9"}).json()["classroom_id"]
    assert api(OWNER, "GET", f"/classrooms/{room}/materials/search?q=numerator").json()["results"][0]["title"] == "notes"
    assert api(OWNER, "GET", f"/classrooms/{other}/materials/search?q=numerator").json()["results"] == []
    assert api(OWNER, "GET", f"/classrooms/{room}/materials/search?q=volcano").json()["results"] == []
    assert api(OTHER, "DELETE", f"/materials/{material['material_id']}").status_code == 403
    assert api(OWNER, "DELETE", f"/materials/{material['material_id']}").status_code == 200
    assert store.material_chunks(room) == []


def test_meaning_search_uses_stored_vectors() -> None:
    chunks = [
        {"material_id": "m", "title": "A", "locator": "p. 1", "text": "plants make sugar", "embedding": np.array([1, 0], np.float32).tobytes(), "dims": 2},
        {"material_id": "m", "title": "A", "locator": "p. 2", "text": "volcanoes erupt", "embedding": np.array([0, 1], np.float32).tobytes(), "dims": 2},
    ]
    hits = materials.rank("photosynthesis", chunks, np.array([1, 0], np.float32))
    assert [(h["locator"], h["method"]) for h in hits] == [("p. 1", "words_and_meaning")]


# --- local AI


@pytest.mark.parametrize("url", ["https://api.example.com", "http://10.0.0.5:11434", "http://127.0.0.1.evil.test"])
def test_ai_refuses_other_computers(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("INTERACTIQ_LLM_MODEL", "qwen3.5:2b")
    monkeypatch.setenv("INTERACTIQ_OLLAMA_URL", url)
    assert llm.status()["ready"] is False
    with pytest.raises(llm.LlmError, match="this machine"):
        llm._url()


def test_ai_refuses_cloud_models_and_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INTERACTIQ_LLM_MODEL", raising=False)
    assert llm.status()["enabled"] is False
    monkeypatch.setenv("INTERACTIQ_LLM_MODEL", "qwen4:35b-cloud")
    assert "cloud model" in llm.status()["reason"]


def _model(monkeypatch: pytest.MonkeyPatch, *answers: object) -> list[dict]:
    calls: list[dict] = []
    replies = list(answers)

    def fake(path: str, body: dict, _timeout: float) -> dict:
        calls.append(body)
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return {"message": {"content": reply if isinstance(reply, str) else json.dumps(reply)}}

    monkeypatch.setenv("INTERACTIQ_LLM_MODEL", "qwen3.5:2b")
    monkeypatch.setattr(llm, "_post", fake)
    monkeypatch.setattr(llm, "status", lambda: {"enabled": True, "ready": True, "model": "qwen3.5:2b", "embed_model": None})
    return calls


def _finish(api, user: dict, body: dict) -> dict:
    response = api(user, "POST", "/ai/insights", json=body)
    assert response.status_code == 202, response.text
    for _ in range(200):
        row = api(user, "GET", f"/ai/insights/{response.json()['insight_id']}").json()
        if row["status"] in {"completed", "failed"}:
            return row
        time.sleep(0.02)
    raise AssertionError("the insight never finished")


def test_answers_keep_only_supported_statements(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _upload(api, room)
    calls = _model(
        monkeypatch,
        {
            "found_in_sources": True,
            "points": [
                {"text": "A fraction has a numerator and a denominator.", "source_ids": ["S1"]},
                {"text": "Most students scored 40% on this.", "source_ids": ["S1"]},
                {"text": "Fractions were invented in Egypt.", "source_ids": ["S9"]},
            ],
        },
    )
    row = _finish(api, OWNER, {"kind": "ask_materials", "scope_type": "classroom", "scope_id": room, "question": "What is a fraction?"})
    assert [p["text"] for p in row["payload"]["points"]] == ["A fraction has a numerator and a denominator."]
    assert row["payload"]["removed_unsupported"] == 2
    assert row["sources"][0]["label"] == "notes, text"
    assert calls[0]["think"] is False
    assert calls[0]["options"]["num_ctx"] <= 4096


def test_invalid_output_is_retried_once_then_reported(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _upload(api, room)
    calls = _model(monkeypatch, "not json")
    row = _finish(api, OWNER, {"kind": "ask_materials", "scope_type": "classroom", "scope_id": room, "question": "What is a fraction?"})
    assert (row["status"], len(calls)) == ("failed", 2)
    assert "usable answer" in row["error"]


def test_model_timeout_is_a_clear_failure(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _upload(api, room)
    _model(monkeypatch, llm.LlmError("The local model took too long to answer."))
    row = _finish(api, OWNER, {"kind": "quiz", "scope_type": "classroom", "scope_id": room, "topic": "fractions"})
    assert (row["status"], "too long" in row["error"]) == ("failed", True)


def test_student_names_never_reach_the_model(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _marks(api, room)
    student = next(s for s in store.list_students(room) if s["display_name"] == "Chen")
    calls = _model(monkeypatch, {"ideas": [{"id": "A2", "idea": "Fold paper strips to compare halves and quarters."}]})
    row = _finish(api, OWNER, {"kind": "progress_narrative", "scope_type": "student", "scope_id": student["student_id"]})
    assert row["status"] == "completed", row
    fractions = next(p for p in row["payload"]["points"] if "Fractions" in p["action"])
    assert fractions["action"] == "Work on Fractions with extra help."
    assert "Chen" not in json.dumps(calls)
    api(OWNER, "DELETE", f"/students/{student['student_id']}")
    assert store.get_insight(row["insight_id"]) is None


def test_ai_off_gives_a_reason_and_interrupted_work_is_closed(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _upload(api, room)
    body = {"kind": "ask_materials", "scope_type": "classroom", "scope_id": room, "question": "What is a fraction?"}
    response = api(OWNER, "POST", "/ai/insights", json=body)
    assert (response.status_code, "No local language model" in response.json()["detail"]) == (503, True)
    stale = store.create_insight(kind="quiz", scope_type="classroom", scope_id=room, classroom_id=room, status="running")
    assert api(OWNER, "GET", f"/ai/insights/{stale['insight_id']}").json()["status"] == "failed"
    assert api(OWNER, "POST", "/ai/insights", json={**body, "scope_type": "session"}).status_code == 422


def test_recordings_go_before_waiting_ai_requests(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _upload(api, room)
    calls = _model(monkeypatch, {"found_in_sources": False, "points": []})
    monkeypatch.setattr(insights, "YIELD_S", 0.01)
    monkeypatch.setattr(worker, "_ACTIVE", {"a-recording"})
    body = {"kind": "ask_materials", "scope_type": "classroom", "scope_id": room, "question": "What is a fraction?"}
    insight_id = api(OWNER, "POST", "/ai/insights", json=body).json()["insight_id"]
    time.sleep(0.2)
    assert (store.get_insight(insight_id)["status"], calls) == ("queued", [])
    worker._ACTIVE.clear()
    for _ in range(200):
        if store.get_insight(insight_id)["status"] == "completed":
            break
        time.sleep(0.02)
    assert store.get_insight(insight_id)["status"] == "completed"


def test_session_insights_are_deleted_with_the_session(api, room: str) -> None:
    session_id = api(OWNER, "POST", "/sessions", json={"title": "S", "consent_recording": True, "classroom_id": room}).json()["session_id"]
    row = store.create_insight(kind="lesson_summary", scope_type="session", scope_id=session_id, classroom_id=room, status="completed")
    assert api(OTHER, "GET", f"/ai/insights/{row['insight_id']}").status_code == 403
    assert api(OWNER, "DELETE", f"/sessions/{session_id}").status_code == 200
    assert store.get_insight(row["insight_id"]) is None


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("Use 3 worked examples.", True),
        ("Ratio stands at 38% now.", True),
        ("Only 7 students understood.", False),
        ("The mark was 4 out of 9.", False),
        ("Results rose to 85%.", False),
    ],
)
def test_invented_figures_are_removed(text: str, ok: bool) -> None:
    evidence = insights.Evidence(facts={"marks": ["ratio: 38%"]}, sources=[{"id": "S1", "label": "n", "text": "ratio"}])
    answer = insights.Answer(found_in_sources=True, points=[{"text": text, "source_ids": ["S1"]}])
    payload, removed = insights.check(answer, evidence)
    assert (len(payload["points"]), removed) == ((1, 0) if ok else (0, 1))


@pytest.mark.parametrize(
    ("options", "kept"),
    [
        (["five", "Five", "two", "one"], None),
        (["True", "False", "N/A", "Not applicable"], None),
        (["A) five", "B) two", "C) one", "D) ten"], ["five", "two", "one", "ten"]),
        (["5.5 cm", "a cell", "b cell", "c"], ["5.5 cm", "a cell", "b cell", "c"]),
    ],
)
def test_quiz_options_are_cleaned_or_refused(options: list[str], kept: list[str] | None) -> None:
    item = {"question": "What is half of it?", "options": options, "answer_index": 0, "topic": "t", "source_ids": ["S1"]}
    evidence = insights.Evidence(sources=[{"id": "S1", "label": "n", "text": "half of 11 is 5.5"}])
    questions = insights.check(insights.Quiz(questions=[item]), evidence)[0]["questions"]
    assert [q["options"] for q in questions] == ([kept] if kept else [])


def test_long_transcripts_are_cut_to_fit_and_say_so() -> None:
    segments = [{"text": "word " * 200, "start_s": i * 60, "end_s": i * 60 + 60, "role": "teacher", "matched_concepts": ["x"] if i == 30 else []} for i in range(40)]
    found, note = insights.transcript_sources({"lesson_analytics": {"segments": segments}, "questions": []})
    assert sum(len(s["text"].split()) for s in found) <= insights.MAX_SOURCE_WORDS
    assert any(1800 <= s["start_s"] < 1860 for s in found)
    assert [s["start_s"] for s in found] == sorted(s["start_s"] for s in found)
    assert "of 8000 transcribed words" in note


# --- facts given to the model


def test_marks_decide_the_next_step_not_the_model() -> None:
    assessments = [{"assessment_id": a, "title": a, "held_on": d} for a, d in (("a", "2026-11-01"), ("b", "2026-12-01"))]
    items = [{"item_id": i, "assessment_id": i, "topic": "Ratio", "max_marks": 10} for i in ("a", "b")]
    items.append({"item_id": "c", "assessment_id": "b", "topic": "Slope", "max_marks": 5})
    scores = [{"item_id": i, "student_id": "s", "marks": m} for i, m in (("a", 6), ("b", 2), ("c", 4))]
    progress = learning.student_progress("s", assessments, items, scores)
    ratio, slope = learning.next_steps(progress)
    assert ratio == {"id": "A1", "action": "Work on Ratio with extra help.", "reason": "40% from 2 marked items. Down 40 points compared with earlier tests."}
    assert slope["action"] == "Check Slope again with a few more questions."
    assert "too few to judge" in slope["reason"]
    assert learning.in_words(progress)[0].startswith("Ratio: 40% from 2 marked item(s). This needs support.")


def test_the_model_cannot_change_or_drop_a_decided_point() -> None:
    evidence = insights.Evidence(items=[{"id": "A1", "action": "Pause longer.", "reason": "6 of 9 questions had no reply."}, {"id": "A2", "action": "Revise ratio.", "reason": "38% average."}])
    answer = insights.Ideas(ideas=[{"id": "A1", "idea": "Count to five before you call on anyone."}, {"id": "A2", "idea": "Most of the 27 students need this."}, {"id": "A9", "idea": "Talk more."}])
    payload, removed = insights.check(answer, evidence)
    assert payload == {"points": [
        {"action": "Pause longer.", "reason": "6 of 9 questions had no reply.", "idea": "Count to five before you call on anyone."},
        {"action": "Revise ratio.", "reason": "38% average.", "idea": None},
    ]}
    assert removed == 1


def test_an_idea_that_repeats_the_point_is_left_out() -> None:
    evidence = insights.Evidence(items=[{"id": "A1", "action": "Work on Ratio with extra help.", "reason": "25%."}])
    for text, kept in (("Work on ratio with extra help.", False), ("Mix paint in fixed parts and compare the colours.", True)):
        payload, _ = insights.check(insights.Ideas(ideas=[{"id": "A1", "idea": text}]), evidence)
        assert bool(payload["points"][0]["idea"]) is kept


def test_a_revision_step_must_name_a_marked_topic() -> None:
    evidence = insights.Evidence(facts={"topics": ["Ratio"]}, sources=[{"id": "S1", "label": "n", "text": "ratio"}])
    steps = [{"topic": t, "activity": "Practise it.", "source_ids": ["S1"]} for t in ("ratio", "Volcanoes")]
    payload, removed = insights.check(insights.RevisionPlan(steps=steps), evidence)
    assert ([s["topic"] for s in payload["steps"]], removed) == (["ratio"], 1)


# --- teacher suggestions


def test_suggestions_state_their_evidence() -> None:
    point = {"created_at": "2026-12-01", "student_talk_pct": 4.0, "questions_teacher": 10, "questions_without_reply": 6, "uncertain_share": 0.0, "missing_concepts": ["ratio"]}
    report = teacher_insights.summarize([point, {**point, "created_at": "2026-12-02"}])
    text = json.dumps(report["suggestions"])
    assert "12 of 20 teacher questions" in text
    assert "ratio" in text
    assert teacher_insights.summarize([])["suggestions"] == []


def test_classroom_insights_combine_sessions_and_marks(api, room: str) -> None:
    _marks(api, room)
    session_id = api(OWNER, "POST", "/sessions", json={"title": "S", "consent_recording": True, "classroom_id": room}).json()["session_id"]
    folder = sessions.analysis_dir(session_id)
    folder.mkdir(parents=True)
    result = {
        "meta": {"duration_s": 60}, "speakers": [{"speaker_id": "T", "role": "teacher"}], "questions": [], "metrics": {"teacher_talk_pct": 90.0},
        "timeline": [{"start_s": 0, "end_s": 60, "speaker_id": "T", "role": "teacher"}],
        "words": [{"text": w, "start_s": i, "end_s": i + 0.5, "speaker_id": "T"} for i, w in enumerate("today we add fractions".split())],
    }
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    sessions.update_session(session_id, status="completed")
    body = api(OWNER, "GET", f"/classrooms/{room}/insights").json()
    assert body["teaching"]["sessions"][0]["teacher_talk_pct"] == 90.0
    assert next(e for e in body["evidence"] if e["topic"] == "Fractions")["sessions_mentioning"] == 1


# --- database


def test_every_table_has_row_level_security() -> None:
    sql = "\n".join(p.read_text(encoding="utf-8") for p in sorted(MIGRATIONS.glob("*.sql"))).lower()
    created = set(re.findall(r"create table if not exists (?:public\.)?(\w+)", sql))
    assert created == set(re.findall(r"alter table (?:public\.)?(\w+) enable row level security", sql)) - {"storage"}
    assert {t.name for t in db.Base.metadata.sorted_tables} <= created


def test_new_migration_is_additive_and_matches_the_models() -> None:
    sql = (MIGRATIONS / "005_learning_intelligence.sql").read_text(encoding="utf-8").lower()
    code = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    assert not re.search(r"\b(drop|truncate|delete from|alter column|rename)\b", code)
    for name in re.findall(r"create table if not exists (\w+)", code):
        block = code.split(f"create table if not exists {name} (", 1)[1].split("\n);", 1)[0]
        columns = {line.split()[0] for line in block.splitlines() if line.strip() and not line.strip().startswith("primary key")}
        assert columns == {c.name for c in db.Base.metadata.tables[name].columns}, name
