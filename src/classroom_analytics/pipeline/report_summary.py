"""The first lines of a report: what was measured, and what a teacher may do with it.

Fixed rules on the numbers of one report, no language model. Measurements and suggestions
are kept apart, and a suggestion always names the number behind it.
"""

from __future__ import annotations

from typing import Any

MANY_UNANSWERED = 0.4
FEW_QUESTIONS = 5
LONG_STRETCH_S = 600.0


def _minutes(seconds: Any) -> str:
    value = float(seconds or 0)
    return f"{value:.0f} s" if value < 90 else f"{value / 60:.0f} min"


def measured(result: dict[str, Any]) -> list[str]:
    """Sentences that only repeat measurements."""
    account = result.get("accounting") or {}
    share = account.get("parts_pct") or {}
    metrics = result.get("metrics") or {}
    participation = result.get("participation") or {}
    lesson = result.get("lesson_analytics") or {}
    lines = []
    if account:
        lines.append(
            f"Of {_minutes(account.get('recording_s'))}, the teacher spoke {share.get('teacher', 0):.0f}%, students {share.get('student', 0):.0f}%, "
            f"and {share.get('silence', 0):.0f}% was silent."
        )
    students = int(metrics.get("num_distinct_students") or 0)
    lines.append(f"At least {students} student voice{'' if students == 1 else 's'} could be told apart. This is not a head count.")
    asked = int(metrics.get("questions_teacher") or 0)
    if asked:
        replied = len(participation.get("student_responses_to_teacher_questions") or [])
        again = len(participation.get("questions_followed_by_another") or [])
        lines.append(
            f"The teacher asked about {asked} question{'' if asked == 1 else 's'}. A student reply was detected for {replied}"
            + (f", and {again} were followed at once by another question." if again else ".")
        )
    own = int(metrics.get("questions_student") or 0)
    if own:
        lines.append(f"Students asked about {own}.")
    if not lesson.get("has_lesson_context"):
        lines.append("Lesson objectives were not configured, so the class was not compared with a plan.")
    elif (lesson.get("shares_pct") or {}).get("on_topic") is not None:
        shares = lesson["shares_pct"]
        lines.append(f"{shares['on_topic']:.0f}% of the speech named or meant the planned topic, and {shares['related']:.0f}% came near it.")
        if lesson.get("missing_concepts"):
            lines.append(f"Planned but not heard: {', '.join(lesson['missing_concepts'][:6])}.")
    return lines


def suggestions(result: dict[str, Any]) -> list[str]:
    """What a teacher may want to check or try. Each names the number that led to it."""
    metrics = result.get("metrics") or {}
    participation = result.get("participation") or {}
    lesson = result.get("lesson_analytics") or {}
    methods = (result.get("meta") or {}).get("methods") or {}
    review = result.get("speaker_review") or {}
    out = []
    if methods.get("teacher_uncertain") and not review.get("manual_corrections_applied"):
        out.append("Check first which voice is the teacher. The automatic choice was unsure, and every other figure depends on it.")
    asked = int(metrics.get("questions_teacher") or 0)
    silent = len(participation.get("unanswered_teacher_questions") or [])
    if asked >= FEW_QUESTIONS and silent / asked >= MANY_UNANSWERED:
        out.append(f"Try a longer pause after questions: no reply was detected for {silent} of {asked}. Quiet replies can be missed, so listen to a few first.")
    if float(metrics.get("longest_uninterrupted_teacher_s") or 0) >= LONG_STRETCH_S:
        out.append(f"The longest stretch of teacher talk was {_minutes(metrics['longest_uninterrupted_teacher_s'])}. A short question or task could break it up.")
    if lesson.get("has_lesson_context") and lesson.get("missing_concepts"):
        out.append(f"Check whether these planned concepts still need teaching: {', '.join(lesson['missing_concepts'][:4])}.")
    if not lesson.get("has_lesson_context"):
        out.append("Add the topic, objectives, and key concepts on the report page to see how the class followed the plan. The recording is not analysed again.")
    return out


LIMITS = (
    "Voices are told apart by a program. Similar or quiet voices can be merged, and names such as S1 are not people.",
    "Student replies of one to three words are often missed or given to the teacher.",
    "Questions are found by their wording and tone. In tests on public classes, about one in three was not a question in the official transcript, or was missed.",
    "Speaking time shows who was heard. It does not show attention, ability, or learning.",
)
