"""Definitions shared by every part of a report, so two pages never disagree."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Sequence
from typing import Any

REPLY_WINDOW_S = 8.0
REPLY_EARLY_S = 0.05
# Speaker windows are coarse, so a teacher turn can run on slightly after the last word.
TEACHER_TAIL_S = 1.0
WORD_REACH_S = 1.0
SPEECH_GAP_S = 0.6

Span = tuple[float, float, str, str | None]  # start, end, role, voice


def speaking_spans(turns: Iterable[Span], words: Iterable[Span]) -> list[Span]:
    """
    Who spoke when, exact enough to time a reply.

    Words have exact times. Voice windows are 1.5 s wide, so a reply taken from them often
    seems to start before the question has ended, and the wait looks like zero. They are
    used only when there are no words.
    """
    spans: list[Span] = []
    for start, end, role, voice in sorted(words, key=lambda word: word[0]):
        if role not in ("teacher", "student"):
            continue
        if spans and spans[-1][2:] == (role, voice) and start - spans[-1][1] <= SPEECH_GAP_S:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end), role, voice)
        else:
            spans.append((start, end, role, voice))
    return spans or sorted(turns, key=lambda turn: turn[0])


def find_reply(question_end_s: float, spans: Iterable[Sequence[Any]]) -> tuple[float | None, float | None]:
    """
    When a student answers a teacher question, and how long the teacher waited.

    The reply is the first student turn that starts within 8 seconds of the question. The
    wait is None when the teacher talked on before the reply, because that is not waiting.
    ``spans`` start with ``start_s, end_s, role`` and are in time order.
    """
    silent_from = question_end_s
    talked_s = 0.0
    for start, end, role, *_ in spans:
        if start > question_end_s + REPLY_WINDOW_S:
            break
        if role == "student" and start >= question_end_s - REPLY_EARLY_S:
            return start, max(0.0, start - silent_from) if talked_s <= TEACHER_TAIL_S else None
        if role == "teacher" and end > question_end_s:
            talked_s += end - max(start, question_end_s)
            silent_from = end
    return None, None


# "..., right?" expects no answer, a quoted question was not put to the class, and a rejected
# one was marked as no question by a person. They stay visible but are not counted.
NOT_COUNTED = frozenset({"rhetorical", "reported", "rejected"})


def is_counted_question(question_type: Any) -> bool:
    return question_type not in NOT_COUNTED


def spoken_turns(timeline: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    One row for each stretch in which a single voice holds the floor.

    The timeline splits speech at every pause. A pause does not end a turn; another voice
    does. ``speech_s`` leaves the pauses out.
    """
    turns: list[dict[str, Any]] = []
    for row in timeline:
        if row.get("role") == "silence" or not row.get("speaker_id"):
            continue
        start, end = float(row.get("start_s") or 0), float(row.get("end_s") or 0)
        if turns and turns[-1]["speaker_id"] == row["speaker_id"]:
            turns[-1]["end_s"] = max(turns[-1]["end_s"], end)
            turns[-1]["speech_s"] += max(0.0, end - start)
        else:
            turns.append({"speaker_id": row["speaker_id"], "role": row.get("role"), "start_s": start, "end_s": end, "speech_s": max(0.0, end - start)})
    return turns


def words_by_turn(
    turns: Sequence[dict[str, Any]], words: Iterable[dict[str, Any]]
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """
    Give every word to exactly one turn. Returns the words of each turn, and words near none.

    A word goes to the turn that holds its middle. At an edge, a turn of the word's own
    speaker within 0.3 s is preferred, because the word was attributed with more context.
    """
    order = sorted(range(len(turns)), key=lambda i: float(turns[i].get("start_s") or 0))
    starts = [float(turns[i].get("start_s") or 0) for i in order]
    groups: list[list[dict[str, Any]]] = [[] for _ in turns]
    loose: list[dict[str, Any]] = []
    for word in words:
        start = float(word.get("start_s") or 0)
        middle = 0.5 * (start + max(start, float(word.get("end_s") or start)))
        at = bisect_right(starts, middle) - 1
        best: tuple[float, int] | None = None
        for position in (at - 1, at, at + 1):
            if not 0 <= position < len(order):
                continue
            turn = turns[order[position]]
            outside = max(float(turn.get("start_s") or 0) - middle, middle - float(turn.get("end_s") or 0), 0.0)
            own = word.get("speaker_id") is not None and turn.get("speaker_id") == word.get("speaker_id")
            score = outside - (0.3 if own else 0.0)
            if outside <= WORD_REACH_S and (best is None or score < best[0]):
                best = (score, order[position])
        (groups[best[1]] if best else loose).append(word)
    return groups, loose


def text_of(words: Iterable[dict[str, Any]]) -> str:
    return " ".join(str(word.get("text") or "").strip() for word in words).strip()
