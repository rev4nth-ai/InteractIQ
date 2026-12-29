"""Learning evidence from real assessment marks. Plain arithmetic, no model.

Every figure carries the amount of evidence behind it. A missing mark is missing,
never zero. Speaking time is not used, because it says nothing about understanding.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from classroom_analytics.pipeline.marksheet import MAX_ITEMS, MAX_ROWS, MarksheetError, parse_marksheet, tidy, topic_key

__all__ = ["MAX_ITEMS", "MAX_ROWS", "MarksheetError", "parse_marksheet"]

STRONG_PCT = 75.0
SUPPORT_PCT = 50.0
REVISION_PCT = 60.0
MIN_ITEMS = 2
MIN_STUDENTS = 3
THRESHOLDS = {
    "strong_at_or_above_pct": STRONG_PCT,
    "needs_support_below_pct": SUPPORT_PCT,
    "class_revision_below_pct": REVISION_PCT,
    "min_items_per_student_topic": MIN_ITEMS,
    "min_students_per_class_topic": MIN_STUDENTS,
}


def _pct(marks: float, maximum: float) -> float | None:
    return round(100.0 * marks / maximum, 1) if maximum > 0 else None


def _rows(assessments: list[dict], items: list[dict], scores: list[dict]) -> list[dict[str, Any]]:
    by_assessment = {a["assessment_id"]: a for a in assessments}
    by_item = {i["item_id"]: i for i in items}
    rows = []
    for score in scores:
        item = by_item.get(score["item_id"])
        assessment = by_assessment.get(item["assessment_id"]) if item else None
        if item is None or assessment is None:
            continue
        rows.append(
            {
                "student_id": score["student_id"],
                "marks": float(score["marks"]),
                "max": float(item["max_marks"]),
                "topic": tidy(item["topic"]),
                "item_id": item["item_id"],
                "assessment_id": assessment["assessment_id"],
                "title": assessment["title"],
                "held_on": str(assessment["held_on"]),
                "saved": str(assessment.get("created_at") or ""),
            }
        )
    # Two tests on one day are ordered by when they were entered, never by their random ids.
    rows.sort(key=lambda r: (r["held_on"], r["saved"], r["assessment_id"]))
    return rows


def _by_assessment(rows: list[dict]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["assessment_id"]].append(row)
    return [
        {
            "assessment_id": key,
            "title": group[0]["title"],
            "held_on": group[0]["held_on"],
            "pct": _pct(sum(r["marks"] for r in group), sum(r["max"] for r in group)),
            "items_marked": len({r["item_id"] for r in group}),
        }
        for key, group in grouped.items()
    ]


def _change(rows: list[dict]) -> float | None:
    """
    Later results against earlier ones, in points.

    The tests are divided into an earlier and a later half, and each half is taken by its
    marks. Comparing only the first and the last test let a two-mark quiz after a full
    exam look like a collapse.
    """
    tests = list(dict.fromkeys(row["assessment_id"] for row in rows))
    if len(tests) < 2:
        return None
    early = set(tests[: len(tests) // 2])
    halves = ([r for r in rows if r["assessment_id"] in early], [r for r in rows if r["assessment_id"] not in early])
    before, after = (_pct(sum(r["marks"] for r in half), sum(r["max"] for r in half)) for half in halves)
    return None if before is None or after is None else round(after - before, 1)


def student_progress(student_id: str, assessments: list[dict], items: list[dict], scores: list[dict]) -> dict[str, Any]:
    rows = [r for r in _rows(assessments, items, scores) if r["student_id"] == student_id]
    topics = []
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[topic_key(row["topic"])].append(row)
    for group in grouped.values():
        pct = _pct(sum(r["marks"] for r in group), sum(r["max"] for r in group))
        history = _by_assessment(group)
        if len(group) < MIN_ITEMS or pct is None:
            status = "not_enough_evidence"
        elif pct >= STRONG_PCT:
            status = "strong"
        elif pct < SUPPORT_PCT:
            status = "needs_support"
        else:
            status = "developing"
        topics.append(
            {
                "topic": group[0]["topic"],
                "pct": pct,
                "items_marked": len(group),
                "assessments": len(history),
                "status": status,
                "change_pct": _change(group),
            }
        )
    topics.sort(key=lambda t: (t["pct"] if t["pct"] is not None else 101.0, t["topic"]))
    history = _by_assessment(rows)
    return {
        "student_id": student_id,
        "assessments": history,
        "overall_pct": _pct(sum(r["marks"] for r in rows), sum(r["max"] for r in rows)),
        "change_pct": _change(rows),
        "topics": topics,
        "strengths": [t["topic"] for t in topics if t["status"] == "strong"],
        "needs_support": [t["topic"] for t in topics if t["status"] == "needs_support"],
        "thresholds": THRESHOLDS,
        "disclaimer": (
            "These figures come only from recorded marks. They describe results on the listed items, "
            "not ability or intelligence."
        ),
    }


def in_words(progress: dict[str, Any], *, limit: int = 8) -> list[str]:
    """One student's results as sentences for the language model. Contains no name."""
    labels = {
        "strong": "This is strong.",
        "developing": "This is developing.",
        "needs_support": "This needs support.",
        "not_enough_evidence": "This is too few marked items to judge.",
    }
    lines = []
    for topic in progress["topics"][:limit]:
        line = f"{topic['topic']}: {topic['pct']:g}% from {topic['items_marked']} marked item(s). {labels[topic['status']]}"
        if topic["change_pct"]:
            line += f" It went {'up' if topic['change_pct'] > 0 else 'down'} by {abs(topic['change_pct']):g} points compared with earlier tests."
        lines.append(line)
    if progress["overall_pct"] is not None:
        lines.append(f"Overall: {progress['overall_pct']:g}% of all marks.")
    return lines


def next_steps(progress: dict[str, Any], *, limit: int = 6) -> list[dict[str, str]]:
    """What the marks say to do next, decided by fixed rules. The wording is shown as it is."""
    verbs = {
        "needs_support": "Work on {topic} with extra help.",
        "developing": "Keep practising {topic}.",
        "strong": "Offer a harder task in {topic}.",
        "not_enough_evidence": "Check {topic} again with a few more questions.",
    }
    steps = []
    for number, topic in enumerate(progress["topics"][:limit], start=1):
        reason = f"{topic['pct']:g}% from {topic['items_marked']} marked item{'' if topic['items_marked'] == 1 else 's'}."
        if topic["status"] == "not_enough_evidence":
            reason += " That is too few to judge."
        if topic["change_pct"]:
            reason += f" {'Up' if topic['change_pct'] > 0 else 'Down'} {abs(topic['change_pct']):g} points compared with earlier tests."
        steps.append({"id": f"A{number}", "action": verbs[topic["status"]].format(topic=topic["topic"]), "reason": reason})
    return steps


def class_overview(students: list[dict], assessments: list[dict], items: list[dict], scores: list[dict]) -> dict[str, Any]:
    rows = _rows(assessments, items, scores)
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[topic_key(row["topic"])].append(row)
    topics = []
    for group in grouped.values():
        per_student: dict[str, list[dict]] = defaultdict(list)
        for row in group:
            per_student[row["student_id"]].append(row)
        student_pcts = [_pct(sum(r["marks"] for r in g), sum(r["max"] for r in g)) or 0.0 for g in per_student.values()]
        average = round(sum(student_pcts) / len(student_pcts), 1)
        enough = len(per_student) >= MIN_STUDENTS
        topics.append(
            {
                "topic": group[0]["topic"],
                "average_pct": average,
                "students_assessed": len(per_student),
                "students_below_support": sum(1 for pct in student_pcts if pct < SUPPORT_PCT),
                "items": len({r["item_id"] for r in group}),
                "status": "not_enough_evidence" if not enough else ("revise" if average < REVISION_PCT else "secure"),
            }
        )
    topics.sort(key=lambda t: (t["average_pct"], t["topic"]))
    return {
        "students": len(students),
        "students_with_marks": len({r["student_id"] for r in rows}),
        "assessments": _by_assessment(rows),
        "topics": topics,
        "topics_to_revise": [t["topic"] for t in topics if t["status"] == "revise"],
        "thresholds": THRESHOLDS,
    }


COMMON_WRONG_SHARE = 0.25
COMMON_WRONG_COUNT = 3


def item_analysis(items: list[dict[str, Any]], students: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    How each question went. For choice questions, also which wrong answer many students share.

    A shared wrong answer is evidence of a misunderstanding to ask about. It is not proof
    of what a student was thinking.
    """
    out = []
    for item in items:
        given = [s["marks"][item["item_id"]] for s in students if item["item_id"] in s["marks"]]
        row: dict[str, Any] = {
            "item_id": item["item_id"],
            "topic": item["topic"],
            "answered": len(given),
            "average_pct": _pct(sum(float(g["marks"]) for g in given), float(item["max_marks"]) * len(given)) if given else None,
            "choices": None,
            "common_wrong": None,
        }
        options = item.get("options")
        chosen = [int(g["answer"]) for g in given if options and str(g.get("answer") or "").isdigit()]
        if options and chosen:
            counts = [chosen.count(i) for i in range(len(options))]
            row["choices"] = counts
            wrong = max((i for i in range(len(options)) if i != item["correct_index"]), key=lambda i: counts[i])
            if counts[wrong] >= COMMON_WRONG_COUNT and counts[wrong] / len(chosen) >= COMMON_WRONG_SHARE:
                row["common_wrong"] = {"option": wrong, "text": options[wrong], "count": counts[wrong], "of": len(chosen)}
        out.append(row)
    return out


def taught_and_understood(overview: dict[str, Any], sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Three separate kinds of evidence for each assessed topic.

    ``taught``: teacher sentences that mention the topic. ``responded``: student turns
    that mention it. ``demonstrated``: marks. Mentions never count as understanding.
    """
    from classroom_analytics.pipeline.lesson_analytics import mentions, sentences_of

    def share(term: str, text: str) -> float:
        """How much of a turn is in sentences that mention the topic."""
        sentences = sentences_of(text)
        total = sum(len(sentence) for sentence in sentences)
        return sum(len(sentence) for sentence in sentences if mentions(term, set(sentence))) / total if total else 0.0

    table = []
    for topic in overview["topics"]:
        term = topic_key(topic["topic"])
        taught_s = 0.0
        responses = 0
        mentioned_in = set()
        for session in sessions:
            for segment in session.get("segments") or []:
                part = share(term, str(segment.get("text") or ""))
                if not part:
                    continue
                if segment.get("role") == "teacher":
                    taught_s += part * float(segment.get("duration_s") or 0)
                    mentioned_in.add(session["session_id"])
                elif segment.get("role") == "student":
                    responses += 1
        table.append(
            {
                "topic": topic["topic"],
                "taught_s": round(taught_s, 1),
                "sessions_mentioning": len(mentioned_in),
                "student_turns_mentioning": responses,
                "average_pct": topic["average_pct"],
                "students_assessed": topic["students_assessed"],
                "demonstrated": topic["status"],
            }
        )
    return table
