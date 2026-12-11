"""Phase 11 question-detection precision guards."""

from __future__ import annotations

from classroom_analytics.pipeline.questions import _is_question_utterance


def test_rejects_declarative_wh_and_incomplete() -> None:
    assert _is_question_utterance(
        "Um, what I want to do today is, uh, spend", role="teacher"
    ) is False
    assert _is_question_utterance("And when I say large inputs, I mean things like", role="teacher") is False
    assert _is_question_utterance("why do we", role="student") is False
    assert _is_question_utterance("ah?", role="teacher") is False
    assert _is_question_utterance("was the first", role="teacher") is False


def test_keeps_clear_interrogatives() -> None:
    assert _is_question_utterance("Why do you think that?", role="teacher") is True
    assert _is_question_utterance("Does it start in mammals?", role="teacher") is True
    assert _is_question_utterance("How many of you agree?", role="teacher") is True
    assert _is_question_utterance("what about the phase?", role="student") is True
