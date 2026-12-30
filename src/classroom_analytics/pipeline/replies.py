"""What happened after each teacher question.

The next speaker is not automatically answering. The teacher may have asked again, answered
the question, or moved on, and several students may reply at once. Every question gets one
outcome, and every linked reply says how clear the link is and why.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from classroom_analytics.pipeline.turns import REPLY_EARLY_S, REPLY_WINDOW_S, TEACHER_TAIL_S, Span

OUTCOME_TEXT = {
    "answered": "a student replied",
    "answered_later": "a student replied after the teacher had said more",
    "several_students": "several students replied",
    "overlapping": "a student started before the question had ended",
    "asked_again": "the teacher went straight on to another question",
    "teacher_went_on": "the teacher answered it or moved on",
    "no_reply_heard": "no reply was heard",
}
REPLIED = frozenset({"answered", "answered_later", "several_students", "overlapping"})


@dataclass(frozen=True)
class LinkSettings:
    """The limits for linking a reply to a question. All are in seconds."""

    window_s: float = REPLY_WINDOW_S  # a reply starts at most this long after the question
    quick_s: float = 3.0  # a reply within this time, with the teacher silent, is a clear one
    group_s: float = 4.0  # other students who start within this time belong to the same reply
    overlap_s: float = 1.5  # a student may start this long before the question ends
    went_on_s: float = 2.0  # so much teacher talk without a reply means the teacher went on

    @classmethod
    def from_env(cls) -> LinkSettings:
        raw = os.environ.get("INTERACTIQ_REPLY_WINDOW_S", "").strip()
        try:
            window = float(raw) if raw else REPLY_WINDOW_S
        except ValueError:
            window = REPLY_WINDOW_S
        return cls(window_s=min(30.0, max(1.0, window)))


def link_replies(
    questions: Sequence[tuple[float, float]], spans: Iterable[Span], settings: LinkSettings | None = None
) -> list[dict[str, Any]]:
    """One outcome for each question. ``questions`` are the start and end of teacher questions in time order."""
    limits = settings or LinkSettings.from_env()
    ordered = sorted(spans, key=lambda span: span[0])
    out = []
    for i, (_, end_s) in enumerate(questions):
        next_s = questions[i + 1][0] if i + 1 < len(questions) else None
        out.append(_one(end_s, next_s, ordered, limits))
    return out


def _one(end_s: float, next_s: float | None, spans: list[Span], limits: LinkSettings) -> dict[str, Any]:
    last_s = end_s + limits.window_s
    silent_from, teacher_s = end_s, 0.0
    for at, (start, stop, role, voice) in enumerate(spans):
        if start > last_s or (next_s is not None and start >= next_s and role == "teacher"):
            break
        if role == "teacher":
            if stop > end_s:
                teacher_s += stop - max(start, end_s)
                silent_from = stop
            continue
        if role != "student":
            continue
        if next_s is not None and start >= next_s:
            break
        if start < end_s - REPLY_EARLY_S:
            # Somebody who was already talking is not answering, unless they start near the
            # end of the question and keep talking after it.
            if start >= end_s - limits.overlap_s and stop >= end_s + 0.5:
                return _reply("overlapping", "weak", start, None, [voice], "the student and the teacher spoke at the same time")
            continue
        wait = max(0.0, start - silent_from) if teacher_s <= TEACHER_TAIL_S else None
        voices = _group(at, spans, limits)
        said_s = sum(b - a for a, b, r, v in spans[at:] if r == "student" and v in voices and a <= start + limits.group_s)
        if len(voices) > 1:
            return _reply("several_students", "likely", start, wait, voices, f"{len(voices)} student voices within {limits.group_s:g} s")
        if wait is None:
            return _reply("answered_later", "weak", start, None, voices, f"the teacher said more for {teacher_s:.1f} s before the reply")
        if start - end_s <= limits.quick_s and said_s >= 0.5:
            return _reply("answered", "likely", start, wait, voices, f"a student spoke {start - end_s:.1f} s after the question")
        why = "the reply is very short" if said_s < 0.5 else f"the reply came {start - end_s:.1f} s after the question"
        return _reply("answered", "weak", start, wait, voices, why)
    if next_s is not None and next_s <= last_s:
        return _none("asked_again")
    return _none("teacher_went_on" if teacher_s >= limits.went_on_s else "no_reply_heard")


def _group(at: int, spans: list[Span], limits: LinkSettings) -> list[str | None]:
    """The student voices that start together, before the teacher speaks again."""
    voices: list[str | None] = []
    for start, stop, role, voice in spans[at:]:
        if start > spans[at][0] + limits.group_s or (role == "teacher" and stop - start > TEACHER_TAIL_S):
            break
        if role == "student" and voice not in voices:
            voices.append(voice)
    return voices


def _reply(outcome: str, certainty: str, start: float, wait: float | None, voices: list[Any], why: str) -> dict[str, Any]:
    return {"outcome": outcome, "certainty": certainty, "reply_s": start, "wait_s": wait, "voices": voices, "why": why}


def _none(outcome: str) -> dict[str, Any]:
    return {"outcome": outcome, "certainty": None, "reply_s": None, "wait_s": None, "voices": [], "why": OUTCOME_TEXT[outcome]}
