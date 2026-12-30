"""Reviewer corrections to the words and questions of a report.

They change the shown copy only. The automated words and questions are kept under
``original_predictions``, and every changed word or question says that a person changed it.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

QUESTION_ACTIONS = frozenset({"set_question", "add_question", "set_reply"})


def _middle(row: dict[str, Any]) -> float:
    start = float(row.get("start_s") or 0)
    return 0.5 * (start + float(row.get("end_s") or start))


def edit_text(words: list[dict[str, Any]], start_s: float, end_s: float, text: str) -> list[dict[str, Any]]:
    """
    Replace what was said between two times. Words that stay the same keep their times.

    New words share the time of the words they replace, so their times are approximate.
    """
    inside = [i for i, word in enumerate(words) if start_s <= _middle(word) < end_s]
    wanted = text.split()
    old = [words[i] for i in inside]
    before = [str(w.get("text") or "").strip().lower() for w in old]
    like = old[0] if old else next((w for w in reversed(words) if _middle(w) < start_s), {})
    fixed: list[dict[str, Any]] = []
    for kind, a0, a1, b0, b1 in SequenceMatcher(None, before, [w.lower() for w in wanted], autojunk=False).get_opcodes():
        if kind == "equal":
            for word, new in zip(old[a0:a1], wanted[b0:b1]):
                fixed.append(word if word.get("text") == new else {**word, "text": new, "edited": True})
            continue
        if b0 == b1:
            continue
        begin = float(old[a0]["start_s"]) if a0 < a1 else (float(old[a0 - 1]["end_s"]) if a0 else start_s)
        stop = float(old[a1 - 1]["end_s"]) if a0 < a1 else (float(old[a0]["start_s"]) if a0 < len(old) else end_s)
        step = max(0.0, stop - begin) / (b1 - b0)
        for k, new in enumerate(wanted[b0:b1]):
            model = old[min(a0 + k, a1 - 1)] if a0 < a1 else (old[a0 - 1] if a0 else like)
            at = begin + k * step
            fixed.append(
                {
                    "language": model.get("language"),
                    "speaker_id": model.get("speaker_id") or "UNKNOWN",
                    "role": model.get("role") or "unknown",
                    "text": new,
                    "start_s": round(at, 3),
                    "end_s": round(at + step, 3),
                    "boundary": False,
                    "assignment_rule": "reviewer",
                    "edited": True,
                }
            )
    at = inside[0] if inside else sum(1 for word in words if _middle(word) < start_s)
    kept = [word for i, word in enumerate(words) if i not in set(inside)]
    return kept[:at] + fixed + kept[at:]


def correct_question(questions: list[dict[str, Any]], item: dict[str, Any], role_by_id: dict[str, str]) -> None:
    """Confirm, reject, sort, or add a question, or say whether it was answered."""
    action = item.get("action")
    if action == "add_question":
        voice = str(item.get("speaker_id") or "UNKNOWN")
        role = role_by_id.get(voice, "unknown")
        role = role if role in {"teacher", "student"} else "unknown"
        number = sum(1 for q in questions if q.get("review") == "added") + 1
        questions.append(
            {
                "id": f"R{number}",
                "text": str(item.get("text") or "").strip(),
                "start_s": item.get("start_s"),
                "end_s": item.get("end_s"),
                "asker_speaker_id": voice,
                "asker_role": role,
                "method": "reviewer",
                "question_type": f"{role}_question" if role != "unknown" else "unclear",
                "confidence": None,
                "review": "added",
                **({"purpose": item["purpose"], "purpose_by": "reviewer"} if item.get("purpose") else {}),
            }
        )
        questions.sort(key=lambda q: float(q.get("start_s") or 0))
        return
    for question in questions:
        if str(question.get("id")) != str(item.get("question_id")):
            continue
        if action == "set_reply":
            question["reply_review"] = item.get("reply")
            continue
        verdict = item.get("verdict")
        if verdict == "rejected":
            question.update(review="rejected", question_type="rejected")
        else:
            if item.get("purpose"):
                question.update(purpose=item["purpose"], purpose_by="reviewer")
            role = str(question.get("asker_role") or "unknown")
            expects_none = question.get("purpose_by") == "reviewer" and question.get("purpose") == "teacher_rhetorical"
            counted = f"{role}_question" if role in {"teacher", "student"} else "unclear"
            question.update(review="confirmed", question_type="rhetorical" if expects_none else counted)
