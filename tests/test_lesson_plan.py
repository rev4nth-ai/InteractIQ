"""The lesson plan of a finished class, evidence for concepts, and reviewer corrections."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from classroom_analytics.api import lesson_meaning, llm, review_store, sessions
from classroom_analytics.api.app import app
from classroom_analytics.pipeline.lesson_analytics import LABELS, analyze_lesson
from classroom_analytics.pipeline.report_summary import measured, suggestions
from classroom_analytics.pipeline.word_corrections import edit_text

SAID = [
    ("T", "Today we talk about digital identity and why a certificate authority vouches for a public key on the web for everybody who visits a site."),
    ("T", "What does a certificate authority do?"),
    ("S1", "A certificate authority checks who owns the key."),
    ("T", "Good. How do you hash a person?"),
    ("S1", "You take the fingerprint and compute a number from it."),
    ("T", "And please bring your lunch money tomorrow."),
]
PLAN = {"topic": "Digital identity", "learning_objectives": ["Explain what a certificate authority does"], "key_concepts": ["certificate authority", "public key", "zero knowledge proof"]}


def _result() -> dict:
    roles = {"T": "teacher", "S1": "student"}
    timeline, words, questions, at = [], [], [], 0.0
    for voice, text in SAID:
        start = at
        for word in text.split():
            words.append({"text": word, "start_s": round(at, 2), "end_s": round(at + 0.28, 2), "speaker_id": voice, "role": roles[voice], "language": "en"})
            at += 0.3
        timeline.append({"start_s": round(start, 2), "end_s": round(at, 2), "speaker_id": voice, "role": roles[voice]})
        if text.endswith("?"):
            questions.append({"id": f"Q{len(questions) + 1}", "text": text, "start_s": round(start, 2), "end_s": round(at, 2), "asker_speaker_id": voice, "asker_role": roles[voice], "question_type": f"{roles[voice]}_question", "method": "text", "confidence": 0.8})
        at += 0.5
    talk = {v: round(sum(r["end_s"] - r["start_s"] for r in timeline if r["speaker_id"] == v), 3) for v in roles}
    return {
        "schema_version": "x",
        "meta": {"recording_id": "r", "duration_s": round(at, 2), "device": "cpu", "methods": {}},
        "speakers": [{"speaker_id": v, "role": roles[v], "total_speech_s": talk[v]} for v in roles],
        "metrics": {"teacher_talk_s": talk["T"], "student_talk_s": talk["S1"], "silence_s": round(at - talk["T"] - talk["S1"], 3), "uncertain_s": 0.0, "questions_teacher": 2, "questions_student": 0, "num_distinct_students": 1},
        "timeline": timeline,
        "words": words,
        "questions": questions,
    }


@pytest.fixture
def class_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("INTERACTIQ_DATABASE_URL", f"sqlite:///{(tmp_path / 'db.sqlite').as_posix()}")
    monkeypatch.delenv("INTERACTIQ_EMBED_MODEL", raising=False)
    doc = sessions.create_session("Digital ID", source_type="local_file", consent_recording=True)
    folder = sessions.analysis_dir(doc["session_id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "result.json").write_text(json.dumps(_result()), encoding="utf-8")
    review_store.save_automated(doc["session_id"], _result())
    sessions.update_session(doc["session_id"], status="completed", duration_s=30.0)
    return doc["session_id"]


def _report(class_id: str) -> dict:
    answer = TestClient(app).get(f"/api/sessions/{class_id}/report")
    assert answer.status_code == 200, answer.text
    return answer.json()["result"]


def _correct(class_id: str, *corrections: dict, status: int = 200) -> dict:
    answer = TestClient(app).post(f"/api/sessions/{class_id}/speaker-corrections", json={"corrections": list(corrections)})
    assert answer.status_code == status, answer.text
    return answer.json()


# --- without a plan


def test_no_plan_is_not_zero_relevance(class_id: str) -> None:
    """The report said "Lesson relevance 0.0%" for a class that had no objectives."""
    lesson = _report(class_id)["lesson_analytics"]
    assert lesson["status"] == "not_configured"
    assert "not configured" in lesson["status_text"]
    for key in ("lesson_relevance_pct", "on_topic_s", "related_s", "off_topic_s", "unclear_s", "concept_coverage_pct"):
        assert lesson[key] is None, key
    assert lesson["off_topic_segments"] == []


def test_a_subject_alone_is_too_broad_to_compare_with() -> None:
    assert analyze_lesson(_result(), {"subject": "Computer science"})["status"] == "not_configured"


def test_the_pdf_and_summary_say_that_nothing_was_configured(class_id: str) -> None:
    from pypdf import PdfReader

    pdf = TestClient(app).get(f"/api/sessions/{class_id}/report.pdf")
    path = sessions.analysis_dir(class_id) / "check.pdf"
    path.write_bytes(pdf.content)
    text = " ".join(" ".join(page.extract_text() or "" for page in PdfReader(str(path)).pages).split())
    assert "Lesson objectives not configured" in text
    assert "0.0%" not in text.split("Lesson alignment")[1].split("Full transcript")[0]
    assert "Whole recording" in text and "100.0%" in text
    result = _report(class_id)
    assert any("not configured" in line for line in measured(result))
    assert any("Add the topic" in line for line in suggestions(result))


# --- with a plan


def test_the_plan_can_be_added_after_the_class(class_id: str) -> None:
    answer = TestClient(app).post(f"/api/sessions/{class_id}/lesson", json=PLAN)
    assert answer.status_code == 200, answer.text
    assert answer.json()["comparing_meaning"] is False  # no model for meanings is set up here
    lesson = _report(class_id)["lesson_analytics"]
    assert lesson["status"] == "configured"
    assert sum(lesson["shares_pct"][label] for label in LABELS) == pytest.approx(100, abs=0.3)
    assert sum(lesson[f"{label}_s"] for label in LABELS) == pytest.approx(lesson["judged_speech_s"], abs=0.01)
    assert lesson["missing_concepts"] == ["zero knowledge proof"]
    assert set(lesson["definitions"]) >= {*LABELS, "whole", "relevance", "coverage"}


def test_evidence_separates_said_explained_asked_and_answered() -> None:
    from classroom_analytics.pipeline.participation import build_participation

    result = _result()
    result["participation"] = build_participation(result)
    rows = {row["concept"]: row for row in analyze_lesson(result, PLAN)["concept_evidence"]}
    assert rows["certificate authority"]["levels"] == {"mentioned": True, "explained": True, "discussed": True, "asked_about": True, "in_student_reply": True}
    assert rows["public key"]["levels"]["mentioned"] and not rows["public key"]["levels"]["in_student_reply"]
    assert not any(rows["zero knowledge proof"]["levels"].values())
    assert any("certificate authority" in quote["text"].lower() for quote in rows["certificate authority"]["quotes"])
    assert all(isinstance(quote["start_s"], float) for quote in rows["certificate authority"]["quotes"])


def test_only_people_who_may_edit_can_change_the_plan(class_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics.api import access

    monkeypatch.setattr(access, "can_edit_session", lambda *a, **k: False)
    assert TestClient(app).post(f"/api/sessions/{class_id}/lesson", json=PLAN).status_code == 403


# --- comparison by meaning, with a stand-in for the model


def _fake_embed(texts: list[str], *, query: bool = False, task: str = "") -> np.ndarray:
    """Two directions: identity and lunch. "Hash" and "fingerprint" mean identity here."""
    rows = []
    for text in texts:
        low = text.lower()
        identity = sum(word in low for word in ("identity", "certificate", "hash", "fingerprint", "key", "proof"))
        rows.append([0.1 + identity, 0.1 + 3 * ("lunch" in low)])
    vectors = np.asarray(rows, dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def test_other_words_for_the_topic_are_found_by_meaning(class_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERACTIQ_EMBED_MODEL", "test-embed")
    monkeypatch.setattr(llm, "embed", _fake_embed)
    monkeypatch.setattr(lesson_meaning, "PASSAGE_WORDS", 6)
    sessions.update_session(class_id, topic="Digital identity")
    plan = {"topic": "Digital identity"}
    asked = next(row for row in _report(class_id)["lesson_analytics"]["segments"] if "hash" in row["text"])
    assert asked["label"] == "off_topic"  # by words alone
    lesson_meaning.work_out(class_id, plan | {"learning_objectives": [], "key_concepts": []}, _result()["words"])
    lesson = _report(class_id)["lesson_analytics"]
    labels = {row["text"].split()[-1]: row["label"] for row in lesson["segments"]}
    assert lesson["method"] == "words_and_meaning"
    assert labels["person?"] == "on_topic"
    assert labels["tomorrow."] == "off_topic"


def test_a_changed_plan_does_not_reuse_the_old_comparison(class_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERACTIQ_EMBED_MODEL", "test-embed")
    calls: list[int] = []
    monkeypatch.setattr(llm, "embed", lambda texts, **k: calls.append(len(texts)) or _fake_embed(texts, **k))
    lesson_meaning.work_out(class_id, PLAN, _result()["words"])
    assert lesson_meaning.stored_meaning(class_id, PLAN) is not None
    changed = {**PLAN, "topic": "Payments"}
    assert lesson_meaning.stored_meaning(class_id, changed) is None
    before = len(calls)
    lesson_meaning.work_out(class_id, changed, _result()["words"])
    assert len(calls) == before + 1  # only the plan is new; the vectors of the class are kept


def test_passages_do_not_depend_on_who_spoke() -> None:
    words = _result()["words"]
    other = [{**w, "speaker_id": "S9"} for w in words]
    assert lesson_meaning.passages_of(words) == lesson_meaning.passages_of(other)
    assert " ".join(p["text"] for p in lesson_meaning.passages_of(words)) == " ".join(w["text"] for w in words)


# --- corrections to words, questions, and replies


def test_a_rejected_question_is_not_counted_but_kept(class_id: str) -> None:
    before = _report(class_id)["metrics"]["questions_teacher"]
    _correct(class_id, {"action": "set_question", "question_id": "Q2", "verdict": "rejected"})
    result = _report(class_id)
    assert result["metrics"]["questions_teacher"] == before - 1
    assert next(q for q in result["questions"] if q["id"] == "Q2")["question_type"] == "rejected"
    assert result["accounting"]["consistent"]
    raw = json.loads((sessions.analysis_dir(class_id) / "result.json").read_text(encoding="utf-8"))
    assert raw == _result()  # the automated result is never rewritten


def test_a_reviewer_can_sort_add_and_answer_questions(class_id: str) -> None:
    _correct(
        class_id,
        {"action": "set_question", "question_id": "Q1", "verdict": "confirmed", "purpose": "teacher_conceptual"},
        {"action": "set_reply", "question_id": "Q1", "reply": "no_reply"},
        {"action": "add_question", "speaker_id": "S1", "text": "Is that a number?", "start_s": 20.0, "end_s": 21.0},
    )
    result = _report(class_id)
    first = next(q for q in result["questions"] if q["id"] == "Q1")
    assert (first["purpose"], first["review"]) == ("teacher_conceptual", "confirmed")
    assert "Q1" in {row["question_id"] for row in result["participation"]["unanswered_teacher_questions"]}
    assert result["metrics"]["teacher_questions_unanswered"] == len(result["participation"]["unanswered_teacher_questions"])
    added = next(q for q in result["questions"] if q.get("review") == "added")
    assert (added["asker_role"], result["metrics"]["questions_student"]) == ("student", 1)
    TestClient(app).post(f"/api/sessions/{class_id}/speaker-corrections", json={"corrections": [], "replace": True})
    assert next(q for q in _report(class_id)["questions"] if q["id"] == "Q1").get("review") is None


def test_a_rejected_question_stays_rejected_when_roles_change(class_id: str) -> None:
    _correct(
        class_id,
        {"action": "set_question", "question_id": "Q1", "verdict": "rejected"},
        {"action": "set_role", "speaker_id": "T", "role": "student"},
        {"action": "set_role", "speaker_id": "S1", "role": "teacher"},
    )
    assert next(q for q in _report(class_id)["questions"] if q["id"] == "Q1")["question_type"] == "rejected"


def test_corrected_text_keeps_the_original_and_the_times(class_id: str) -> None:
    turn = _result()["timeline"][2]
    _correct(class_id, {"action": "edit_text", "start_s": turn["start_s"], "end_s": turn["end_s"], "text": "A certificate authority verifies who really owns the key."})
    result = _report(class_id)
    inside = [w for w in result["words"] if turn["start_s"] <= w["start_s"] < turn["end_s"]]
    assert " ".join(w["text"] for w in inside) == "A certificate authority verifies who really owns the key."
    assert [w["text"] for w in inside if w.get("edited")] == ["verifies", "really"]
    assert [w["start_s"] for w in inside] == sorted(w["start_s"] for w in inside)
    assert any(w["text"] == "checks" for w in result["original_predictions"]["words"])


def test_editing_text_handles_empty_and_new_text() -> None:
    words = _result()["words"]
    assert len(edit_text(words, 0.0, 1.0, "")) < len(words)
    longer = edit_text(words, 0.0, 0.6, "Good morning everybody today we")
    assert [w["text"] for w in longer[:5]] == ["Good", "morning", "everybody", "today", "we"]
    assert [w["start_s"] for w in longer] == sorted(w["start_s"] for w in longer)


@pytest.mark.parametrize(
    "item",
    [
        {"action": "set_question", "question_id": "Q1"},
        {"action": "set_question", "verdict": "rejected"},
        {"action": "set_question", "question_id": "Q1", "verdict": "confirmed", "purpose": "clever"},
        {"action": "set_reply", "question_id": "Q1", "reply": "maybe"},
        {"action": "edit_text", "start_s": 1, "end_s": 2},
        {"action": "add_question", "speaker_id": "T", "text": "  ", "start_s": 1, "end_s": 2},
    ],
)
def test_incomplete_corrections_are_refused(class_id: str, item: dict) -> None:
    _correct(class_id, item, status=422)


def test_terms_said_often_leave_out_everyday_words() -> None:
    result = _result()
    result["words"] = [{**w, "start_s": w["start_s"] / 4, "end_s": w["end_s"] / 4} for _ in range(4) for w in result["words"]]
    terms = [row["term"] for row in analyze_lesson(result, {})["frequent_terms"]]
    assert "certificate authority" in terms
    assert not {"that's", "today", "good", "the"} & set(terms)


def test_a_problem_with_the_comparison_never_fails_a_finished_class(class_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics.api import worker

    def broken(_session_id: str) -> bool:
        raise RuntimeError("no threads left")

    monkeypatch.setattr(lesson_meaning, "start", broken)
    worker._compare_by_meaning(class_id)
    assert sessions.read_session(class_id)["status"] == "completed"


def test_a_similar_meaning_never_counts_as_a_concept_that_was_said() -> None:
    """The 72-minute class got 100% coverage although nobody said "zero knowledge proof"."""
    result = _result()
    end = result["meta"]["duration_s"]
    meaning = {"passages": [{"start_s": 0.0, "end_s": end, "level": "on_topic", "closest": "zero knowledge proof", "concepts": ["zero knowledge proof"]}], "objectives": {}}
    lesson = analyze_lesson(result, PLAN, meaning=meaning)
    assert lesson["missing_concepts"] == ["zero knowledge proof"]
    row = next(r for r in lesson["concept_evidence"] if r["concept"] == "zero knowledge proof")
    assert not any(row["levels"].values()) and row["turns"] == 0
    assert row["similar_at_s"]
