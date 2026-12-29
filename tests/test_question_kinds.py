"""What a question asks for, judged by its wording. The examples are from public classes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from classroom_analytics.api import sessions
from classroom_analytics.api.report_loader import load_report_result
from classroom_analytics.pipeline.question_kinds import KINDS, kind_of


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("So, what is identity?", "recall"),
        ("Alright, so is is a birth certificate identity?", "recall"),
        ("How many elements this power set will have?", "recall"),
        ("Who knows what a poverty line is?", "recall"),
        ("And, you know, can robots overtake the world?", "recall"),
        ("Why?", "understanding"),
        ("Uh, now, why it failed?", "understanding"),
        ("What will that one mean?", "understanding"),
        ("Do you know how, do you know how they do that?", "understanding"),
        ("What happens when stuff gets in?", "understanding"),
        ("What loss function should we use?", "application"),
        ("But what if they try to smash you?", "application"),
        ("So you put zero here, and then what do you get?", "application"),
        ("How many of you plan to get your diploma on the blockchain?", "other"),
        ("I said, I say, who wants to say what identity is?", "other"),
        ("Are you feeling comfortable with that?", "other"),
        ("Uh, Olivia?", "other"),
        ("Which one?", "other"),
        ("", "other"),
    ],
)
def test_kind_follows_the_wording(text: str, kind: str) -> None:
    assert kind_of(text) == kind


def test_a_very_long_question_is_sorted_quickly() -> None:
    assert kind_of("so and then we said that it was " * 3000 + "why?") in KINDS


def test_every_report_has_the_kinds_but_check_ins_have_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    session_id = sessions.create_session("Class", consent_recording=True)["session_id"]
    folder = sessions.analysis_dir(session_id)
    folder.mkdir(parents=True)
    questions = [
        {"id": "Q1", "text": "Why do leaves fall?", "question_type": "teacher_question", "asker_role": "teacher", "start_s": 1, "end_s": 2},
        {"id": "Q2", "text": "That is clear, right?", "question_type": "rhetorical", "asker_role": "teacher", "start_s": 3, "end_s": 4},
    ]
    result = {"meta": {"duration_s": 9}, "speakers": [{"speaker_id": "T", "role": "teacher"}], "timeline": [], "words": [], "questions": questions, "metrics": {}}
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    shown = load_report_result(session_id)["questions"]
    assert [q.get("kind") for q in shown] == ["understanding", None]
    assert "kind" not in (folder / "result.json").read_text(encoding="utf-8")
