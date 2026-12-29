"""Numbers a teacher reads. Each test reproduces a mistake found in review."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from classroom_analytics.api import insights, materials, review_store, sessions, worker
from classroom_analytics.api.app import app
from classroom_analytics.files import swap_in
from classroom_analytics.ground_truth import GroundTruthError, draft_from_prediction, validate_ground_truth
from classroom_analytics.pipeline import learning, teacher_insights
from classroom_analytics.pipeline.accuracy_eval import evaluate_ground_truth
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.lesson_analytics import analyze_lesson, mentions, sentences_of
from classroom_analytics.pipeline.metrics import build_role_timeline, compute_metrics, compute_wait_times
from classroom_analytics.pipeline.participation import build_participation
from classroom_analytics.pipeline.questions import Question, detect_questions
from classroom_analytics.pipeline.role_metrics import sync_roles
from classroom_analytics.pipeline.speaker_intelligence import apply_corrections, build_speaker_intelligence
from classroom_analytics.pipeline.timeline import SpeakerSegment, build_timeline
from classroom_analytics.pipeline.turns import find_reply, spoken_turns, words_by_turn
from classroom_analytics.pipeline.windows import SpeechWindow
from classroom_analytics.pipeline.word_assign import AssignedWord, assign_words, keep_sentences_together

ROLES = {"T": "teacher", "S1": "student", "S2": "student"}


def _turn(start: float, end: float, speaker: str | None) -> dict:
    return {"start_s": start, "end_s": end, "speaker_id": speaker, "role": ROLES.get(speaker or "", "silence" if speaker is None else "unknown")}


def _say(text: str, start: float, speaker: str = "T", each: float = 0.3) -> list[dict]:
    return [
        {"text": w, "start_s": round(start + i * each, 3), "end_s": round(start + (i + 1) * each - 0.02, 3), "speaker_id": speaker, "role": ROLES.get(speaker, "unknown"), "language": "en"}
        for i, w in enumerate(text.split())
    ]


def _assigned(rows: list[dict]) -> list[AssignedWord]:
    return [AssignedWord(r["text"], r["start_s"], r["end_s"], "en", r["speaker_id"], r["role"]) for r in rows]


def _question(start: float, end: float, kind: str = "teacher_question") -> Question:
    return Question("Q1", "What is it?", start, end, "T", "teacher", "text", kind)


# --- who spoke when


def test_quick_answers_are_not_overlap_and_not_unanswered() -> None:
    """A lively lesson: ten questions, each answered at once."""
    windows, labels, words = [], [], []
    for exchange in range(10):
        for speaker in (0, 1):
            base = exchange * 6.0 + speaker * 3.0
            for hop in range(3):
                windows.append(SpeechWindow(len(windows), base + hop * 0.75, base + hop * 0.75 + 1.5))
                labels.append(speaker)
            words += [Word(w, base + 0.2 + i * 0.5, base + 0.6 + i * 0.5, "en") for i, w in enumerate(("What is it now?" if speaker == 0 else "It is a cell.").split())]
    segments = build_timeline(windows, np.array(labels), duration_s=60.0)
    assert {s.speaker_id for s in segments} == {"SPK_00", "SPK_01"}
    roles = {"SPK_00": "teacher", "SPK_01": "student"}
    questions = detect_questions(assign_words(words, segments, roles))
    metrics = compute_metrics(segments, roles, questions, duration_s=60.0)
    assert (metrics.questions_teacher, metrics.teacher_questions_unanswered) == (10, 0)


def test_waiting_does_not_include_the_teacher_talking_on() -> None:
    spans = [(0.0, 60.0, "teacher"), (60.5, 62.0, "student")]
    assert find_reply(8.0, spans) == (None, None)  # 52 seconds later is not a reply
    assert find_reply(57.0, spans) == (60.5, None)  # a reply, but the teacher never waited
    assert find_reply(60.0, spans) == (60.5, 0.5)
    assert find_reply(60.52, spans)[0] == 60.5  # the reply starts 20 ms early


def test_the_two_report_sections_agree_on_unanswered_questions() -> None:
    segments = [SpeakerSegment("T", 0, 5), SpeakerSegment("S1", 5, 7), SpeakerSegment("T", 7, 20), SpeakerSegment("S1", 31, 33)]
    questions = [_question(3, 5), _question(18, 20), _question(19, 20, "rhetorical")]
    average, unanswered, waits = compute_wait_times(questions, segments, ROLES)
    result = {
        "timeline": build_role_timeline(segments, ROLES, duration_s=40.0), "questions": [q.to_dict() for q in questions],
        "metrics": compute_metrics(segments, ROLES, questions, duration_s=40.0).to_dict(), "meta": {"duration_s": 40.0}, "words": [],
    }
    participation = build_participation(result)
    assert unanswered == len(participation["unanswered_teacher_questions"]) == 1
    assert (average, waits) == (0.0, [0.0])
    assert participation["teacher_questions"] == result["metrics"]["questions_teacher"] == 2


def test_waiting_is_timed_on_words_not_on_voice_windows() -> None:
    # From a public class: the student's window reached back over the end of the question.
    segments = [SpeakerSegment("T", 0, 4.4), SpeakerSegment("S1", 4.4, 9), SpeakerSegment("T", 9, 20)]
    words = [*_say("What does it do, Olivia?", 2.0), *_say("Um, depending on the task.", 7.3, "S1"), *_say("Good. And why is that? Let us see.", 9.5)]
    questions = [_question(2.0, 4.5), _question(11.0, 12.0)]
    spoken = [(w["start_s"], w["end_s"], w["speaker_id"]) for w in words]
    assert compute_wait_times(questions, segments, ROLES)[2] == []  # windows alone: the reply seems to come before the question ends
    average, unanswered, _ = compute_wait_times(questions, segments, ROLES, spoken)
    assert (round(average, 2), unanswered) == (2.8, 1)

    result = {
        "timeline": build_role_timeline(segments, ROLES, duration_s=20.0), "questions": [q.to_dict() for q in questions],
        "metrics": compute_metrics(segments, ROLES, questions, duration_s=20.0, words=spoken).to_dict(), "meta": {"duration_s": 20.0}, "words": words,
    }
    reply = build_participation(result)["student_responses_to_teacher_questions"][0]
    assert (reply["response_speaker_id"], reply["wait_s"], result["metrics"]["wait_time_avg_s"]) == ("S1", 2.8, 2.8)
    assert sync_roles(result, ROLES)["metrics"]["wait_time_avg_s"] == 2.8  # and after a correction


def test_a_pause_does_not_end_a_turn() -> None:
    rows = [_turn(0, 5, "T"), _turn(5, 8, None), _turn(8, 12, "T"), _turn(12, 13, "S1"), _turn(13, 20, "T")]
    assert [(t["speaker_id"], t["speech_s"]) for t in spoken_turns(rows)] == [("T", 9.0), ("S1", 1.0), ("T", 7.0)]


def test_an_interruption_needs_an_unfinished_sentence() -> None:
    rows = [_turn(0, 1.5, "T"), _turn(1.5, 3, "S1"), _turn(3, 4.5, "T"), _turn(4.5, 6, "S1")]
    words = _say("What is this called?", 0.1) + _say("A cell wall.", 1.6, "S1") + _say("And the cell wall", 3.1) + _say("Miss, I know!", 4.6, "S1")
    found = build_participation({"timeline": rows, "words": words, "meta": {"duration_s": 6}})["possible_interruptions"]
    assert [i["start_s"] for i in found] == [4.5]


def test_every_word_belongs_to_one_turn() -> None:
    rows = [_turn(0, 2, "T"), _turn(2, 4, "S1")]
    words = _say("one two three four five six seven eight", 0.0, each=0.49)
    groups, loose = words_by_turn(rows, [*words, {"text": "late", "start_s": 9, "end_s": 9.2}])
    assert sum(map(len, groups)) == 8
    assert [w["text"] for w in loose] == ["late"]


def test_stray_words_join_their_sentence_and_the_timeline_follows() -> None:
    segments = [SpeakerSegment("T", 0.0, 3.0), SpeakerSegment("S1", 3.0, 8.0)]
    words = _assigned(_say("So what happens when we heat the", 0.0) + _say("water up?", 3.0, "S1") + _say("It turns into steam because of heat.", 3.8, "S1"))
    together, painted, moved = keep_sentences_together(words, segments)
    assert moved == 2
    assert {w.speaker_id for w in together[:9]} == {"T"} and {w.speaker_id for w in together[9:]} == {"S1"}
    assert [(s.speaker_id, round(s.end_s, 2)) for s in painted] == [("T", 3.58), ("S1", 8.0)]


def test_a_real_change_of_speaker_inside_a_sentence_is_kept() -> None:
    words = _assigned(_say("The answer is", 0.0) + _say("seven because we add them", 1.0, "S1"))
    assert keep_sentences_together(words, [SpeakerSegment("T", 0, 1), SpeakerSegment("S1", 1, 3)])[2] == 0


def test_report_parts_add_up_to_the_recording() -> None:
    segments = [SpeakerSegment("T", 0, 50), SpeakerSegment("S1", 50, 60), SpeakerSegment("U", 60, 80)]
    metrics = compute_metrics(segments, {**ROLES, "U": "unassigned"}, [], duration_s=100.0, silence_s=25.0)
    assert metrics.teacher_talk_s + metrics.student_talk_s + metrics.silence_s + metrics.uncertain_s == pytest.approx(100.0)


# --- questions


def _asked(text: str, speaker: str = "T") -> list[tuple[str, str]]:
    return [(q.text, q.question_type) for q in detect_questions(_assigned(_say(text, 0.0, speaker)))]


def test_the_transcribers_question_mark_is_trusted() -> None:
    long = "So if the temperature of the water keeps on rising in this pan over the next ten minutes then the volume of the gas above it does what exactly according to the law we saw?"
    assert _asked(long) == [(long, "teacher_question")]
    assert _asked("Okay, right?") == [] and _asked("Ah?") == []


def test_check_ins_are_listed_but_not_counted() -> None:
    assert _asked("So that gives us five, right?")[0][1] == "rhetorical"
    assert _asked("Is that right?", "S1")[0][1] == "student_question"


def test_question_times_come_from_their_own_words() -> None:
    words = _assigned(_say("This is a long explanation of how the pump works in practice.", 0.0) + _say("Why?", 20.0) + _say("Because pressure falls.", 20.5))
    [question] = detect_questions(words)
    assert (question.start_s, question.end_s) == (20.0, 20.28)


# --- lesson


def _lesson(text: str, **plan) -> dict:
    words = _say(text, 0.0)
    return analyze_lesson({"timeline": [_turn(0, words[-1]["end_s"], "T")], "words": words, "questions": []}, plan)


@pytest.mark.parametrize("plan", [{"subject": "IT"}, {"syllabus_text": "Students will have to work in a group and say what they think about it."}, {"learning_objectives": ["Students will understand how volcanoes form"]}])
def test_common_words_do_not_make_a_lesson_relevant(plan: dict) -> None:
    said = "Now it is time to work in your group and have a look at it. Students will say what they think. We will understand it."
    assert _lesson(said, topic="Volcanoes", **plan)["lesson_relevance_pct"] == 0


@pytest.mark.parametrize(
    ("concept", "said", "heard"),
    [
        ("Fractions", "a fraction has two parts", True), ("Angle", "these angles are equal", True), ("states of matter", "matter has three states", True),
        ("theories", "that theory is old", True), ("multiply", "we are multiplying now", True), ("Ratio", "rational numbers", False), ("Physics", "physical education", False),
        ("news", "a new idea", False), ("states of matter", "it does not matter. The United States is large", False), ("between", "put it between them", True),
        ("भिन्न", "यह भिन्न है", True), ("дроби", "это дроби", True),
    ],
)
def test_planned_concepts_are_heard_in_their_common_forms(concept: str, said: str, heard: bool) -> None:
    assert any(mentions(concept, set(sentence)) for sentence in sentences_of(said)) is heard


def test_an_objective_needs_its_own_words() -> None:
    plan = {"learning_objectives": ["Students will understand how plants make food"]}
    assert _lesson("Students will make a list and understand the plan.", **plan)["objective_coverage"][0]["mentioned"] is False
    assert _lesson("Plants use light. That is their food.", **plan)["objective_coverage"][0]["mentioned"] is True


# --- corrections


def _result() -> dict:
    rows = [_turn(0, 70, "T"), _turn(70, 90, "S1"), _turn(90, 100, "S2")]
    words = _say("What is this?", 60) + _say("A cell.", 70.1, "S1")
    speakers = [{"speaker_id": s, "role": ROLES[s], "total_speech_s": 1.0} for s in ("T", "S1", "S2")]
    return {"meta": {"duration_s": 100}, "speakers": speakers, "timeline": rows, "words": words, "questions": [], "metrics": {"silence_s": 0}}


def test_labels_name_the_id_a_correction_uses() -> None:
    result = _result()
    result["timeline"] = [_turn(0, 5, "S2"), _turn(5, 90, "T"), _turn(90, 100, "S1")]
    labels = {p["speaker_id"]: p["anonymous_label"] for p in build_speaker_intelligence(result)["profiles"]}
    assert labels == {"T": "Teacher", "S1": "Student S1", "S2": "Student S2"}


def test_renaming_onto_the_teacher_keeps_the_teacher() -> None:
    fixed = apply_corrections(_result(), [{"action": "relabel", "speaker_id": "S1", "new_speaker_id": "T"}])
    assert (fixed["metrics"]["teacher_talk_s"], fixed["metrics"]["student_talk_s"]) == (90.0, 10.0)


def test_a_role_chosen_with_a_merge_is_applied_to_the_joined_speaker() -> None:
    fixed = apply_corrections(_result(), [{"action": "merge", "speaker_id": "T", "into_speaker_id": "S1"}, {"action": "set_role", "speaker_id": "S1", "role": "teacher"}])
    assert (fixed["metrics"]["teacher_talk_s"], fixed["metrics"]["student_talk_s"]) == (90.0, 10.0)


@pytest.fixture()
def saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, str]:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    for name in ("INTERACTIQ_DATABASE_URL", "SUPABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    client = TestClient(app)
    session_id = client.post("/api/sessions", json={"title": "S", "consent_recording": True, "key_concepts": ["cell"]}).json()["session_id"]
    folder = sessions.analysis_dir(session_id)
    folder.mkdir(parents=True)
    (folder / "result.json").write_text(json.dumps(_result()), encoding="utf-8")
    sessions.update_session(session_id, status="completed", duration_s=100.0)
    return client, session_id


def test_simultaneous_corrections_are_both_kept(saved) -> None:
    client, session_id = saved
    spans = [{"action": "mark_uncertain", "start_s": i, "end_s": i + 1, "speaker_id": "T"} for i in range(12)]
    codes: list[int] = []
    threads = [threading.Thread(target=lambda s=s: codes.append(client.post(f"/api/sessions/{session_id}/speaker-corrections", json={"corrections": [s]}).status_code)) for s in spans]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert codes == [200] * 12
    assert len(review_store.read_corrections(session_id)) == 12


def test_every_copy_of_a_report_follows_a_correction(saved) -> None:
    from classroom_analytics.api import db
    from classroom_analytics.api.learning_db import open_session

    client, session_id = saved
    client.post(f"/api/sessions/{session_id}/speaker-corrections", json={"corrections": [{"action": "set_role", "speaker_id": "S2", "role": "teacher"}]})
    assert "| Teacher talk | 80.0% (1m 20.0s) |" in client.get(f"/api/sessions/{session_id}/report.md").text
    with open_session() as handle:
        assert handle.get(db.TalkTimeRow, session_id).teacher_talk_s == 80.0


def test_an_older_report_gets_its_missing_sections(saved) -> None:
    client, session_id = saved
    path = sessions.analysis_dir(session_id) / "result.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    old.update(speaker_intelligence={}, lesson_analytics={})
    old["questions"] = [{**_question(60, 60.9).to_dict(), "end_s": 60.9}]
    path.write_text(json.dumps(old), encoding="utf-8")
    result = client.get(f"/api/sessions/{session_id}/report").json()["result"]
    assert len(result["participation"]["unanswered_teacher_questions"]) == 1


def test_a_rejected_microphone_is_named(tmp_path: Path) -> None:
    from classroom_analytics.api.speaker_review import review_result

    notes = review_result(_result(), mixed_wav=tmp_path / "x.wav", mic_wav=None, mic_problem="The recording is silent.")["speaker_review"]["notes"]
    assert any("could not be used: The recording is silent." in note for note in notes)


def test_a_session_that_cannot_start_does_not_block_ai(saved, monkeypatch: pytest.MonkeyPatch) -> None:
    _, session_id = saved
    sessions.update_session(session_id, status="uploaded", audio_ready=True)
    monkeypatch.setattr(worker, "_ACTIVE", set())
    monkeypatch.setattr(sessions, "update_session", lambda *_a, **_k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        worker.start_analysis(session_id)
    assert worker.audio_active() is False


# --- marks and trends


def test_two_tests_on_one_day_keep_their_order() -> None:
    first = {"assessment_id": "z", "title": "Morning", "held_on": "2026-11-02", "created_at": "2026-11-02T09:00:00"}
    second = {"assessment_id": "a", "title": "Afternoon", "held_on": "2026-11-02", "created_at": "2026-11-02T14:00:00"}
    items = [{"item_id": k, "assessment_id": k, "topic": "Ratio", "max_marks": 10} for k in "za"]
    scores = [{"item_id": "z", "student_id": "x", "marks": 3}, {"item_id": "a", "student_id": "x", "marks": 8}]
    assert learning.student_progress("x", [second, first], items, scores)["change_pct"] == 50.0


def test_a_tiny_quiz_after_an_exam_is_not_a_collapse() -> None:
    tests = [{"assessment_id": k, "title": k, "held_on": f"2026-1{i}-02"} for i, k in enumerate("ab")] + [{"assessment_id": "c", "title": "c", "held_on": "2026-12-15"}]
    items = [{"item_id": k, "assessment_id": k, "topic": "Ratio", "max_marks": m} for k, m in (("a", 25), ("b", 25), ("c", 2))]
    scores = [{"item_id": k, "student_id": "x", "marks": m} for k, m in (("a", 21), ("b", 23), ("c", 0))]
    assert learning.student_progress("x", tests, items, scores)["change_pct"] == 1.2


def test_reading_a_report_does_not_load_pytorch() -> None:
    """The website process is small. Loading PyTorch into it would cost a tenth of the server's memory."""
    import subprocess
    import sys

    code = "import sys; import classroom_analytics.api.app, classroom_analytics.api.report_loader, classroom_analytics.api.worker, classroom_analytics.api.speaker_review, classroom_analytics.pipeline.speaker_intelligence, classroom_analytics.pipeline.accuracy_eval; print('torch' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**__import__("os").environ, "PYTHONPATH": "src"}, check=True)
    assert done.stdout.strip() == "False"


def test_time_on_a_topic_counts_only_its_sentences() -> None:
    overview = {"topics": [{"topic": "Fractions", "average_pct": 50, "students_assessed": 3, "status": "revise"}]}
    said = "Open your books. Sit down please everyone. A fraction names equal parts. Close the door."
    [row] = learning.taught_and_understood(overview, [{"session_id": "s", "segments": [{"role": "teacher", "duration_s": 30.0, "text": said}]}])
    assert row["taught_s"] == 10.0


def test_the_unclear_share_is_a_share_of_speech() -> None:
    result = {"meta": {"duration_s": 1200}, "metrics": {"teacher_talk_s": 60, "student_talk_s": 20, "uncertain_s": 20}}
    point = teacher_insights.session_point({"session_id": "s"}, result)
    assert point["uncertain_share"] == 0.2


# --- materials and AI checks


def test_a_file_is_swapped_even_if_someone_is_reading_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows refuses to replace an open file for a moment."""
    new, old = tmp_path / "new", tmp_path / "old"
    new.write_text("new", encoding="utf-8")
    old.write_text("old", encoding="utf-8")
    replace, refusals = Path.replace, iter([True, True])

    def busy(self: Path, target: Path) -> Path:
        if next(refusals, False):
            raise PermissionError(5, "Access is denied")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", busy)
    swap_in(new, old)
    assert (old.read_text(encoding="utf-8"), new.exists()) == ("new", False)


def test_a_new_document_does_not_win_because_it_has_no_vectors_yet() -> None:
    def chunk(text: str, vector: list[float] | None) -> dict:
        packed = np.asarray(vector, dtype=np.float32).tobytes() if vector else None
        return {"material_id": text[:4], "title": "t", "locator": "p. 1", "text": text, "embedding": packed, "dims": 2 if vector else None}

    chunks = [chunk("Photosynthesis turns light into sugar inside the leaf", [0.8, 0.6]), chunk("The bus leaves at noon and plants are not allowed", None)]
    ranked = materials.rank("how do plants eat", chunks, np.asarray([1.0, 0.0], dtype=np.float32))
    assert ranked[0]["text"].startswith("Photosynthesis")


def test_one_shared_word_does_not_make_a_passage_relevant() -> None:
    def chunk(text: str, vector: list[float]) -> dict:
        return {"material_id": "m", "title": "t", "locator": "p. 1", "text": text, "embedding": np.asarray(vector, dtype=np.float32).tobytes(), "dims": 2}

    chunks = [chunk("A sentence of ten years was passed in Paris", [0.3, 0.95]), chunk("Magma leaves the volcano as lava", [0.0, 1.0])]
    away = np.asarray([1.0, 0.0], dtype=np.float32)  # nothing here is close in meaning
    assert materials.rank("What does a verb do in a sentence?", chunks, away) == []
    assert [hit["text"][:5] for hit in materials.rank("lava", chunks, away)] == ["Magma"]  # an exact term is still found
    assert len(materials.rank("What does a verb do in a sentence?", chunks, None)) == 1  # word search alone stays generous


def test_maths_quiz_questions_survive_the_number_check() -> None:
    evidence = insights.Evidence(sources=[{"id": "S1", "label": "p. 1", "text": "A percentage is a part of a hundred."}])
    item = insights.QuizItem(question="What is 25% of 40?", options=["10", "15", "20", "25"], answer_index=0, topic="Percent", source_ids=["S1"])
    assert len(insights.check(insights.Quiz(questions=[item]), evidence)[0]["questions"]) == 1
    uncited = item.model_copy(update={"source_ids": ["S9"]})
    assert insights.check(insights.Quiz(questions=[uncited]), evidence)[0]["questions"] == []


def test_quiz_questions_that_ask_for_the_untrue_option_are_dropped() -> None:
    """The local model marked "resistor" as the part that is NOT in a circuit."""
    evidence = insights.Evidence(sources=[{"id": "S1", "label": "p. 1", "text": "Resistors, capacitors, and coils are parts of a circuit."}])
    options = ["Resistor", "Capacitor", "Transistor", "Light bulb"]
    items = [
        insights.QuizItem(question=q, options=options, answer_index=0, topic="Circuits", source_ids=["S1"])
        for q in ("Which of the following is NOT a part of a circuit?", "Which part is listed first?")
    ]
    items.append(items[1].model_copy(update={"question": "How many parts?", "options": ["5", "6", "7", "answer_id"]}))
    payload, removed = insights.check(insights.Quiz(questions=items), evidence)
    assert ([q["question"] for q in payload["questions"]], removed) == (["Which part is listed first?"], 2)


def test_quiz_keys_must_hold_when_the_model_takes_its_own_quiz(monkeypatch: pytest.MonkeyPatch) -> None:
    def question(text: str, options: list[str], key: int) -> dict:
        return {"question": text, "options": options, "answer_index": key, "source_ids": ["S1"]}

    evidence = insights.Evidence(sources=[{"id": "S1", "label": "p. 1", "text": "Large appliances use AC. g is 9.8 metres or 32 feet per second squared."}])
    true_options = {"AC", "9.8 metres", "32 feet"}
    seen: list[str] = []

    def second_try(_system: str, prompt: str, schema, **_kwargs):
        seen.append(prompt)
        listed = [line for line in prompt.splitlines() if line[1:3] == ". "]
        return schema(correct=[line[0] for line in listed if line[3:] in true_options]), {}

    monkeypatch.setattr(insights.llm, "generate", second_try)
    good = question("What do large appliances use?", ["AC", "DC", "Steam", "Coal"], 0)
    wrong_key = question("What powers a refrigerator?", ["AC", "DC", "Steam", "Coal"], 1)
    two_right = question("How large is g?", ["9.8 metres", "32 feet", "1 metre", "Nothing"], 0)
    unknown = question("Who found gravity?", ["Newton", "Bohr", "Curie", "Gauss"], 0)
    assert insights._keys_that_hold([good, wrong_key, two_right, unknown], evidence) == [good]
    assert seen[0].index("A. Steam") < seen[0].index("B. AC")  # another order than before


def test_a_revision_step_shows_passages_of_its_own_topic() -> None:
    """The model cited the French Revolution for a step about photosynthesis."""
    evidence = insights.Evidence(
        facts={"topics": ["Photosynthesis", "French Revolution", "Slope"]},
        sources=[
            {"id": "S1", "label": "a", "text": "Leaves make sugar.", "topic": "Photosynthesis"},
            {"id": "S2", "label": "b", "text": "The king fell.", "topic": "French Revolution"},
        ],
    )
    steps = [
        insights.Step(topic="photosynthesis", activity="Draw a leaf and label what goes in and out.", source_ids=["S2"]),
        insights.Step(topic="Slope", activity="Draw three lines and find each slope.", source_ids=["S1"]),
        insights.Step(topic="Volcanoes", activity="Read about lava.", source_ids=["S1"]),
    ]
    payload, removed = insights.check(insights.RevisionPlan(steps=steps), evidence)
    assert [(s["topic"], s["source_ids"]) for s in payload["steps"]] == [("photosynthesis", ["S1"]), ("Slope", [])]
    assert removed == 1


def test_a_revision_plan_has_one_readable_step_for_each_topic() -> None:
    evidence = insights.Evidence(facts={"topics": ["Slope"]}, sources=[{"id": "S1", "label": "a", "text": "Slope is rise over run.", "topic": "Slope"}])
    steps = [
        insights.Step(topic="Slope", activity="The student will read S1 and S2 to find the slope of three ramps.", source_ids=["S1"]),
        insights.Step(topic="slope", activity="Read it again.", source_ids=["S1"]),
    ]
    [step] = insights.check(insights.RevisionPlan(steps=steps), evidence)[0]["steps"]
    assert step["activity"] == "The student will read the passages to find the slope of three ramps."


def test_each_topic_is_searched_for_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    passages = {"Photosynthesis": ["Leaves make sugar."], "French Revolution": ["The king fell.", "Leaves make sugar."]}
    monkeypatch.setattr(
        insights, "material_sources",
        lambda _room, topic, limit: [{"id": f"S{i}", "label": "p. 1", "text": t} for i, t in enumerate(passages[topic], start=1)],
    )
    found = insights.topic_sources("room", list(passages))
    assert [(s["id"], s["topic"], s["text"]) for s in found] == [("S1", "Photosynthesis", "Leaves make sugar."), ("S2", "French Revolution", "The king fell.")]


def test_ids_with_brackets_still_count() -> None:
    """The prompt shows "[A1]" and "[S1]". The model copied the brackets, and every idea was lost."""
    evidence = insights.Evidence(items=[{"id": "A1", "action": "Keep practising slope.", "reason": "50% from 2 marked items."}])
    ideas = insights.Ideas(ideas=[insights.Idea(id="[A1]", idea="Draw three ramps and compare how steep they are.")])
    assert insights.check(ideas, evidence)[0]["points"][0]["idea"] == "Draw three ramps and compare how steep they are."
    source = insights.Evidence(sources=[{"id": "S1", "label": "p. 1", "text": "Osmosis moves water."}])
    answer = insights.Answer(found_in_sources=True, points=[insights.Cited(text="Osmosis moves water.", source_ids=["[S1]"])])
    assert insights.check(answer, source)[0]["points"][0]["source_ids"] == ["S1"]


def test_repeated_points_and_unmentioned_years_are_handled() -> None:
    source = {"id": "S1", "label": "p. 1", "text": "In the Terror 16,594 people were executed with the guillotine."}
    points = [
        insights.Cited(text="People saw that the American Revolution created a country without a king.", source_ids=["S1"]),
        insights.Cited(text="They saw that the American Revolution created a country without a king.", source_ids=["S1"]),
        insights.Cited(text="Records count 16,594 people executed with the guillotine.", source_ids=["S1"]),
    ]
    payload, removed = insights.check(insights.Answer(found_in_sources=True, points=points), insights.Evidence(sources=[source]))
    assert (len(payload["points"]), removed) == (2, 0)
    assert "1795" in insights.not_mentioned("How many people were killed in 1795?", [source])
    assert insights.not_mentioned("Who were the 16,594 people, and what is 1/2 of 10?", [source]) is None


def test_invented_concepts_are_removed() -> None:
    evidence = insights.Evidence(sources=[{"id": "S1", "label": "p. 1", "text": "Osmosis moves water."}])
    outline = insights.Outline(objectives=[insights.Cited(text="Explain osmosis", source_ids=["S1"])], concepts=["osmosis", "Quantum tunnelling"])
    assert insights.check(outline, evidence) == ({"objectives": [{"text": "Explain osmosis", "source_ids": ["S1"]}], "concepts": ["osmosis"]}, 1)


def test_halves_may_be_rounded_either_way() -> None:
    allowed = insights._allowed_numbers(insights.Evidence(facts={"average": 62.5, "other": 71.2}))
    assert {"62", "63", "71"} <= allowed and "72" not in allowed


# --- accuracy against a person's annotation


def _annotation(turns: list[tuple[float, float, str]], **extra) -> dict:
    rows = [{"start_s": a, "end_s": b, "speaker_id": s, "transcript": ""} for a, b, s in turns]
    return {"recording_id": "r", "duration_s": 100.0, "annotation_version": "2.0", "annotator": "AB", "review_status": "verified", "turns": rows, **extra}


def test_attribution_is_measured_in_time_not_turns() -> None:
    predicted = {**_result(), "timeline": [_turn(0, 100, "T")]}
    scores = evaluate_ground_truth(predicted, _annotation([(0, 60, "T"), (60, 100, "S1")]))
    assert scores["diarization"]["speaker_attribution_accuracy"] == pytest.approx(0.6, abs=0.01)
    assert (scores["roles"]["student"]["found"], scores["talk_time"]["student_abs_error_s"]) == (0.0, 40.0)


def test_missed_short_answers_are_counted() -> None:
    predicted = {**_result(), "timeline": [_turn(0, 50, "T"), _turn(50, 51.5, "S1"), _turn(51.5, 100, "T")]}
    truth = _annotation([(0, 50, "T"), (50, 51.5, "S1"), (51.5, 80, "T"), (80, 81, "S1"), (81, 99, "T")])
    assert evaluate_ground_truth(predicted, truth)["roles"]["student"]["short_turns"] == {"count": 2, "heard": 2, "right_role": 1}


def test_unreviewed_questions_are_not_scored() -> None:
    predicted = {**_result(), "questions": [_question(60, 61).to_dict()]}
    draft = {**draft_from_prediction({**predicted, "meta": {"duration_s": 100, "recording_id": "r"}}), "annotator": "AB", "review_status": "verified"}
    scores = evaluate_ground_truth(predicted, draft)
    assert scores["questions"]["available"] is False
    assert "identical" in scores["warnings"][0]
    draft["questions"][0]["question_status"] = "not_question"
    assert evaluate_ground_truth(predicted, draft)["questions"]["teacher"]["fp"] == 1


def test_an_annotation_can_cover_part_of_a_class() -> None:
    result = _result()
    truth = _annotation([(60, 70, "T"), (70, 80, "S1")], scope_start_s=60, scope_end_s=80, transcripts_reviewed=True)
    truth["turns"][0]["transcript"], truth["turns"][1]["transcript"] = "What is this?", "A cell."
    scores = evaluate_ground_truth(result, truth)
    assert scores["diarization"]["der"] == 0.0
    assert (scores["transcription"]["wer"], scores["words"]["speakers"]["student_words_found"]) == (0.0, 1.0)
    assert any("Only the part from 60 s to 80 s" in w for w in scores["warnings"])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"turns": [{"start_s": None, "end_s": 2, "speaker_id": "T"}]}, "number of seconds"),
        ({"turns": [{"start_s": 0, "end_s": float("nan"), "speaker_id": "T"}]}, "number of seconds"),
        ({"turns": [{"start_s": 0, "end_s": 9, "speaker_id": "T"}, {"start_s": 5, "end_s": 12, "speaker_id": "S1"}]}, "Use OVERLAP"),
        ({"scope_start_s": 50, "scope_end_s": 20}, "inside the recording"),
    ],
)
def test_impossible_annotations_are_explained(change: dict, message: str) -> None:
    with pytest.raises(GroundTruthError, match=message):
        validate_ground_truth({**_annotation([(0, 5, "T")]), **change})
