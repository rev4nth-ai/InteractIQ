"""How each planned concept came up in class, with times and quotes as evidence.

Five separate observations. None of them shows that a student understood the concept:

- mentioned:        somebody said it
- explained:        the teacher spoke about it at some length
- discussed:        the teacher and a student both spoke about it close together
- asked_about:      a counted question names it
- in_student_reply: a student used it while answering a teacher question
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

from classroom_analytics.pipeline.turns import is_counted_question

LEVEL_TEXT = {
    "mentioned": "said in class",
    "explained": "the teacher spoke about it at length",
    "discussed": "the teacher and a student both spoke about it",
    "asked_about": "a question named it",
    "in_student_reply": "a student used it in a reply",
}
EXPLAINED_WORDS = 25
NEAR_S = 60.0
QUOTES = 3
QUOTE_WORDS = 30


def concept_evidence(
    concepts: list[str],
    turns: list[dict[str, Any]],
    questions: list[dict[str, Any]],
    replies: list[dict[str, Any]],
    names_it: Callable[[str, str], bool],
) -> list[dict[str, Any]]:
    """One row for each concept. ``names_it(concept, text)`` decides whether a text is about it."""
    counted = [q for q in questions if is_counted_question(q.get("question_type"))]
    reply_starts = [float(r["response_start_s"]) for r in replies if r.get("response_start_s") is not None]
    rows = []
    for concept in concepts:
        about = [turn for turn in turns if concept in turn.get("matched_concepts", ())]
        similar = [turn["start_s"] for turn in turns if concept in turn.get("meant_concepts", ())]
        teacher = [t for t in about if t["role"] == "teacher"]
        students = [t for t in about if t["role"] == "student"]
        asked = [q for q in counted if names_it(concept, str(q.get("text") or ""))]
        answered = [
            t for t in students if len(t["text"].split()) >= 4 and any(t["start_s"] - 1 <= start < t["end_s"] for start in reply_starts)
        ]
        levels = {
            "mentioned": bool(about),
            "explained": any(len(t["text"].split()) >= EXPLAINED_WORDS for t in teacher),
            "discussed": any(abs(a["start_s"] - b["start_s"]) <= NEAR_S for a in teacher for b in students),
            "asked_about": bool(asked),
            "in_student_reply": bool(answered),
        }
        rows.append(
            {
                "concept": concept,
                "levels": levels,
                "turns": len(about),
                "speech_s": round(sum(t["duration_s"] for t in about), 1),
                "teacher_turns": len(teacher),
                "student_turns": len(students),
                "questions": [{"start_s": q.get("start_s"), "asker_role": q.get("asker_role"), "text": _quote(q.get("text"))} for q in asked[:QUOTES]],
                "question_count": len(asked),
                # Only a hint for concepts that nobody named: something similar was said here.
                "similar_at_s": similar[:QUOTES] if not about else [],
                "quotes": [
                    {"start_s": t["start_s"], "role": t["role"], "speaker_id": t.get("speaker_id"), "text": _around(t["text"], concept, names_it)}
                    for t in _best(teacher, students, answered)
                ],
            }
        )
    return rows


def _best(teacher: list[dict[str, Any]], students: list[dict[str, Any]], answered: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The longest teacher turn, a student reply if there is one, and one more, in time order."""
    chosen: list[dict[str, Any]] = []
    for group in (sorted(teacher, key=lambda t: -t["duration_s"])[:1], answered[:1], sorted(students, key=lambda t: -t["duration_s"]), teacher):
        for turn in group:
            if len(chosen) < QUOTES and all(turn is not kept for kept in chosen):
                chosen.append(turn)
    return sorted(chosen, key=lambda t: t["start_s"])


def _quote(text: Any) -> str:
    words = str(text or "").split()
    return " ".join(words[:QUOTE_WORDS]) + (" \u2026" if len(words) > QUOTE_WORDS else "")


def _around(text: str, concept: str, names_it: Callable[[str, str], bool]) -> str:
    """The part of a long turn that is about the concept."""
    words = text.split()
    for start in range(0, max(1, len(words) - QUOTE_WORDS + 1), 5):
        piece = " ".join(words[start : start + QUOTE_WORDS])
        if names_it(concept, piece):
            return ("\u2026 " if start else "") + piece + (" \u2026" if start + QUOTE_WORDS < len(words) else "")
    return _quote(text)


# Words that are frequent in any conversation and say nothing about its subject.
TALK = frozenset(
    """
    actually really maybe probably basically literally something anything everything nothing somebody anybody everybody someone
    anyone everyone course question questions sort kind little bit lot guess mean means thank thanks please sorry guys folks
    don't doesn't didn't can't won't isn't aren't wasn't it's that's there's what's i'm you're we're they're i've you've we've
    he's she's who's let's i'll you'll we'll they'll i'd you'd we'd they'd wouldn't couldn't shouldn't haven't hasn't
    done went come came goes happen happens happened called talk talking talked said says saying tell told ask asked asking
    whole today tomorrow yesterday year years minute minutes second seconds hundred thousand million billion percent
    example thing things stuff place case part whatever else ever never always already still even though yet somehow anyway
    big small great nice cool wrong true false long short high low old real better best sure
    """.split()
)


def frequent_terms(text_tokens: list[list[str]], ignored: frozenset[str], *, limit: int = 12) -> list[dict[str, Any]]:
    """
    Words and pairs that come up often in a class. A teacher can pick lesson terms from them.

    They show what was said, not what was planned, so they are never used for a score.
    """
    singles: Counter[str] = Counter()
    pairs: Counter[tuple[str, str]] = Counter()

    def useful(token: str) -> bool:
        return len(token) > 2 and "'" not in token and token not in ignored and token not in TALK and not token.isdigit()

    for sentence in text_tokens:
        singles.update(token for token in sentence if useful(token))
        pairs.update((a, b) for a, b in zip(sentence, sentence[1:]) if useful(a) and useful(b) and a != b)
    found = [(count, " ".join(pair)) for pair, count in pairs.items() if count >= 3]
    inside: Counter[str] = Counter()
    for count, pair in found:
        for token in pair.split():
            inside[token] += count
    found += [(count, token) for token, count in singles.items() if len(token) > 3 and count - inside[token] >= 5]
    found.sort(key=lambda item: (-item[0], item[1]))
    return [{"term": term, "times": count} for count, term in found[:limit]]
