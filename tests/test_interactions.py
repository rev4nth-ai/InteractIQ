"""Replies, question purposes, and one account of time. Each case comes from the Digital ID report."""

from __future__ import annotations

import pytest

from classroom_analytics.pipeline.accounting import talk_account, union_s
from classroom_analytics.pipeline.metrics import build_role_timeline, compute_metrics
from classroom_analytics.pipeline.participation import build_participation
from classroom_analytics.pipeline.question_kinds import PURPOSE_TEXT, purpose_of
from classroom_analytics.pipeline.questions import _question_type, detect_questions
from classroom_analytics.pipeline.replies import LinkSettings, link_replies
from classroom_analytics.pipeline.role_metrics import recount
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.vad import VadSegment
from classroom_analytics.pipeline.word_assign import AssignedWord

ROLES = {"T": "teacher", "S1": "student", "S2": "student", "U": "unassigned", "UNKNOWN": "unknown"}


def _words(*said: tuple[str, float, str], each: float = 0.3) -> list[AssignedWord]:
    out = []
    for text, start, speaker in said:
        for i, word in enumerate(text.split()):
            out.append(AssignedWord(word, start + i * each, start + (i + 1) * each - 0.02, "en", speaker, ROLES[speaker]))
    return out


# --- what followed a question


@pytest.mark.parametrize(
    ("spans", "outcome", "voices"),
    [
        ([(5.6, 8.0, "student", "S1")], "answered", ["S1"]),
        ([(5.2, 9.0, "teacher", "T"), (9.5, 11.0, "student", "S1")], "answered_later", ["S1"]),
        ([(5.6, 6.5, "student", "S1"), (7.0, 8.0, "student", "S2")], "several_students", ["S1", "S2"]),
        ([(4.2, 7.0, "student", "S1")], "overlapping", ["S1"]),
        ([(5.2, 12.0, "teacher", "T")], "teacher_went_on", []),
        ([(30.0, 31.0, "student", "S1")], "no_reply_heard", []),
        ([(1.0, 4.9, "student", "S1")], "no_reply_heard", []),  # somebody who had already finished is not answering
    ],
)
def test_every_question_gets_one_outcome(spans: list, outcome: str, voices: list) -> None:
    (link,) = link_replies([(3.0, 5.0)], [(3.0, 5.0, "teacher", "T"), *spans])
    assert (link["outcome"], link["voices"]) == (outcome, voices)


def test_a_reply_belongs_to_the_last_of_several_questions() -> None:
    """Two questions in a row were both linked to the same answer."""
    spans = [(0.0, 2.0, "teacher", "T"), (2.5, 4.0, "teacher", "T"), (4.5, 6.0, "student", "S1")]
    links = link_replies([(0.0, 2.0), (2.5, 4.0)], spans)
    assert [link["outcome"] for link in links] == ["asked_again", "answered"]


def test_the_reply_window_can_be_set(monkeypatch: pytest.MonkeyPatch) -> None:
    spans = [(0.0, 2.0, "teacher", "T"), (7.0, 9.0, "student", "S1")]
    assert link_replies([(0.0, 2.0)], spans, LinkSettings(window_s=4))[0]["outcome"] == "no_reply_heard"
    monkeypatch.setenv("INTERACTIQ_REPLY_WINDOW_S", "4")
    assert link_replies([(0.0, 2.0)], spans)[0]["outcome"] == "no_reply_heard"
    monkeypatch.setenv("INTERACTIQ_REPLY_WINDOW_S", "soon")
    assert link_replies([(0.0, 2.0)], spans)[0]["outcome"] == "answered"


# --- which sentences are questions


def _kinds(*said: tuple[str, float, str]) -> list[tuple[str, str]]:
    return [(q.text, q.question_type) for q in detect_questions(_words(*said))]


def test_a_question_cut_by_a_short_sound_counts_once() -> None:
    found = _kinds(("How many of you want a diploma", 0.0, "T"), ("uh", 2.2, "S1"), ("on the blockchain?", 2.6, "T"))
    assert found == [("How many of you want a diploma on the blockchain?", "teacher_question")]


def test_two_separate_questions_stay_two() -> None:
    assert len(_kinds(("What is a cell?", 0.0, "T"), ("What is a wall?", 1.5, "T"))) == 2


@pytest.mark.parametrize("text", ["When you type an address, you visit my server.", "What you do is you use a key to solve it.", "what the society makes"])
def test_a_statement_of_a_student_is_not_a_question(text: str) -> None:
    assert _kinds((text, 0.0, "S1")) == []


def test_a_student_question_without_a_mark_is_still_found() -> None:
    assert _kinds(("How do we know the key is right.", 0.0, "S1")) == [("How do we know the key is right.", "student_question")]


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ('He says, "What do you see?"', "reported"),
        ('Why?"', "reported"),
        ("and I said, Could you open it for me?", "reported"),
        ("I said, I say, who wants to say what identity is?", "teacher_question"),
        ("So James, are you saying your identity is not unique?", "teacher_question"),
        ("What did he say?", "teacher_question"),
        ("But how do you know?", "teacher_question"),
        ("That is the problem, you know?", "rhetorical"),
        ("It is unique, right?", "rhetorical"),
        ("So, what you do is you square the error, right?", "rhetorical"),
        ("What is the error, right?", "teacher_question"),
    ],
)
def test_quoted_and_rhetorical_questions_are_kept_apart(text: str, kind: str) -> None:
    assert _question_type(text, "teacher")[0] == kind


@pytest.mark.parametrize(
    ("text", "role", "purpose"),
    [
        ("So, what is identity?", "teacher", "teacher_knowledge_check"),
        ("Why would a bank share its data?", "teacher", "teacher_conceptual"),
        ("Wait, you mean the public key?", "teacher", "teacher_clarification"),
        ("How many of you have a passport?", "teacher", "administrative"),
        ("Questions about this?", "teacher", "administrative"),
        ("What does that mean?", "student", "student_clarification"),
        ("How do you hash a person?", "student", "student_conceptual"),
        ("But what about privacy?", "student", "student_discussion"),
        ("Any of it?", "teacher", "uncertain"),
        ("What is identity?", "unknown", "uncertain"),
    ],
)
def test_purposes(text: str, role: str, purpose: str) -> None:
    assert purpose_of(text, role) == purpose
    assert purpose in PURPOSE_TEXT


# --- one account of the time


def test_the_summary_and_the_table_show_the_same_talk_time() -> None:
    """The summary said 2488.3 s for the teacher and the table 2499.3 s."""
    segments = [SpeakerSegment("T", 0.0, 60.0), SpeakerSegment("S1", 60.0, 90.0), SpeakerSegment("UNKNOWN", 90.0, 92.0), SpeakerSegment("U", 92.0, 95.0)]
    vad = [VadSegment(0.0, 20.0), VadSegment(25.0, 58.0), VadSegment(61.0, 88.0), VadSegment(90.0, 98.0)]  # it hears pauses and a late sound
    metrics = compute_metrics(segments, ROLES, [], duration_s=100.0, vad_segments=vad)
    assert (metrics.teacher_talk_s, metrics.student_talk_s) == (60.0, 30.0)
    assert metrics.silence_s == 2.0  # 98 to 100: neither voices nor the detector
    assert metrics.uncertain_s == 8.0
    result = {
        "meta": {"duration_s": 100.0},
        "metrics": metrics.to_dict(),
        "timeline": build_role_timeline(segments, ROLES, duration_s=100.0),
        "speakers": [{"speaker_id": k, "role": ROLES[k], "total_speech_s": v} for k, v in (("T", 60.0), ("S1", 30.0), ("U", 3.0))],
    }
    result["participation"] = build_participation(result)
    account = talk_account(result)
    assert account["consistent"], account["disagreements"]
    assert account["parts_s"] == {"teacher": 60.0, "student": 30.0, "other_voice": 3.0, "overlap": 0.0, "unnamed": 5.0, "silence": 2.0}
    assert sum(account["parts_s"].values()) == account["accounted_s"] == 100.0


def test_overlap_is_its_own_part_and_never_counted_twice() -> None:
    segments = [SpeakerSegment("T", 0.0, 6.0), SpeakerSegment("OVERLAP", 5.0, 7.0), SpeakerSegment("S1", 7.0, 10.0)]
    roles = {**ROLES, "OVERLAP": "unknown"}
    metrics = compute_metrics(segments, roles, [], duration_s=10.0)
    timeline = build_role_timeline(segments, roles, duration_s=10.0)
    account = talk_account({"meta": {"duration_s": 10.0}, "metrics": metrics.to_dict(), "timeline": timeline})
    assert (account["parts_s"]["teacher"], account["parts_s"]["overlap"], account["parts_s"]["student"]) == (6.0, 1.0, 3.0)
    assert account["consistent"]


def test_a_report_that_disagrees_is_noticed_and_repaired() -> None:
    old = {
        "meta": {"duration_s": 100.0},
        "metrics": {"teacher_talk_s": 57.3, "student_talk_s": 29.1, "silence_s": 13.6, "uncertain_s": 0.0},
        "timeline": [{"start_s": 0, "end_s": 60, "speaker_id": "T", "role": "teacher"}, {"start_s": 60, "end_s": 90, "speaker_id": "S1", "role": "student"}],
        "speakers": [{"speaker_id": "T", "role": "teacher", "total_speech_s": 60.0}, {"speaker_id": "S1", "role": "student", "total_speech_s": 30.0}],
        "questions": [],
    }
    account = talk_account(old)
    assert not account["consistent"]
    assert {row["name"] for row in account["disagreements"]} >= {"Teacher talk in the summary", "Silence in the summary"}
    repaired = recount(old)
    assert talk_account(repaired)["consistent"]
    assert (repaired["metrics"]["teacher_talk_s"], repaired["metrics"]["silence_s"]) == (60.0, 10.0)
    assert old["metrics"]["teacher_talk_s"] == 57.3  # the stored report is not changed


def test_union_ignores_overlaps_and_time_outside() -> None:
    assert union_s([(-5, 2), (1, 3), (8, 20)], 10) == 5


# --- participation


def _class() -> dict:
    turns = [(0, 30, "T"), (30, 31, "S1"), (31, 60, "T"), (60, 61, "S1"), (61, 62, "S2"), (62, 90, "T"), (90, 91, "S1"), (91, 92, "T"), (92, 93, "S1"), (93, 120, "S2")]
    return {
        "meta": {"duration_s": 120.0},
        "metrics": {},
        "timeline": [{"start_s": a, "end_s": b, "speaker_id": s, "role": ROLES[s]} for a, b, s in turns],
        "words": [],
        "questions": [],
    }


def test_participation_describes_how_a_voice_took_part() -> None:
    found = build_participation(_class())
    rows = {row["speaker_id"]: row for row in found["speakers"]}
    assert rows["S1"]["patterns"] == ["short"]
    assert "long" in rows["S2"]["patterns"] and "more_late" in rows["S2"]["patterns"]
    assert (rows["S2"]["longest_turn_s"], rows["S2"]["shortest_turn_s"]) == (27.0, 1.0)
    assert rows["T"]["patterns"] == []
    said = " ".join(found["pattern_text"].values()).lower()
    assert not any(word in said for word in ("weak", "attent", "lazy", "good", "bad", "clever"))


def test_exchanges_and_activity_add_up() -> None:
    found = build_participation(_class())
    exchanges = found["exchanges"]
    assert (exchanges["teacher_to_student"], exchanges["student_to_teacher"], exchanges["student_to_student"]) == (4, 3, 2)
    assert sum(pair["count"] for pair in exchanges["pairs"]) == 9
    for row in found["speakers"]:
        assert sum(found["activity"]["voices"][row["speaker_id"]]) == pytest.approx(row["talk_s"], abs=0.6)


def test_a_reviewer_decides_about_a_reply() -> None:
    result = _class()
    result["questions"] = [{"id": "Q1", "text": "What is it?", "start_s": 28.0, "end_s": 29.8, "asker_speaker_id": "T", "asker_role": "teacher", "question_type": "teacher_question"}]
    assert len(build_participation(result)["student_responses_to_teacher_questions"]) == 1
    result["questions"][0]["reply_review"] = "no_reply"
    found = build_participation(result)
    assert found["student_responses_to_teacher_questions"] == []
    assert found["unanswered_teacher_questions"][0]["why"] == "a reviewer marked that nobody answered"
