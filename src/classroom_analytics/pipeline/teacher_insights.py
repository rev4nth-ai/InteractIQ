"""Trends across a classroom's analysed sessions, with rule-based suggestions.

Each suggestion states the measurement and the limit that triggered it. Nothing here
rates a teacher, and speaker figures remain automated estimates.
"""

from __future__ import annotations

from typing import Any

LOW_STUDENT_TALK_PCT = 10.0
UNANSWERED_SHARE = 0.4
MIN_QUESTIONS = 5
UNCERTAIN_SHARE = 0.10


def session_point(session: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    metrics = result.get("metrics") or {}
    lesson = result.get("lesson_analytics") or {}
    participation = result.get("participation") or {}
    duration = float((result.get("meta") or {}).get("duration_s") or 0)
    uncertain = float(metrics.get("uncertain_s") or 0)
    speech = uncertain + float(metrics.get("teacher_talk_s") or 0) + float(metrics.get("student_talk_s") or 0)
    asked = int(metrics.get("questions_teacher") or 0)
    return {
        "session_id": session["session_id"],
        "title": session.get("title"),
        "created_at": session.get("created_at"),
        "duration_s": duration or None,
        "teacher_talk_pct": metrics.get("teacher_talk_pct"),
        "student_talk_pct": metrics.get("student_talk_pct"),
        "questions_teacher": asked,
        "questions_student": int(metrics.get("questions_student") or 0),
        "questions_without_reply": len(participation.get("unanswered_teacher_questions") or []),
        "uncertain_share": round(uncertain / speech, 3) if speech else None,
        "lesson_relevance_pct": lesson.get("lesson_relevance_pct") if lesson.get("has_lesson_context") else None,
        "concept_coverage_pct": lesson.get("concept_coverage_pct"),
        "missing_concepts": list(lesson.get("missing_concepts") or []),
        "corrected": bool((result.get("speaker_review") or {}).get("manual_corrections_applied")),
    }


def summarize(points: list[dict[str, Any]], overview: dict[str, Any] | None = None) -> dict[str, Any]:
    points = sorted(points, key=lambda p: str(p.get("created_at") or ""))
    suggestions: list[dict[str, str]] = []

    def suggest(action: str, evidence: str) -> None:
        suggestions.append({"action": action, "evidence": evidence})

    recent = points[-3:]
    asked = sum(p["questions_teacher"] for p in recent)
    silent = sum(p["questions_without_reply"] for p in recent)
    if asked >= MIN_QUESTIONS and silent / asked >= UNANSWERED_SHARE:
        suggest(
            "Pause longer after questions, or ask students to discuss in pairs before answering.",
            f"No student reply was detected within 8 seconds for {silent} of {asked} teacher questions in the last {len(recent)} session(s).",
        )
    talk = [float(p["student_talk_pct"]) for p in recent if p.get("student_talk_pct") is not None]
    if len(talk) >= 2 and max(talk) < LOW_STUDENT_TALK_PCT:
        suggest(
            "Plan one activity where students explain their thinking aloud.",
            f"Detected student talk stayed below {LOW_STUDENT_TALK_PCT:g}% in the last {len(talk)} sessions. Quiet or distant students may be under-counted.",
        )
    if points and points[-1]["missing_concepts"]:
        missing = points[-1]["missing_concepts"][:4]
        suggest(f"Check whether these planned concepts still need teaching: {', '.join(missing)}.", "They were not heard in the latest session's transcript.")
    for topic in (overview or {}).get("topics") or []:
        if topic["status"] == "revise" and len(suggestions) < 6:
            suggest(
                f"Revise {topic['topic']}.",
                f"The class average is {topic['average_pct']:g}% across {topic['students_assessed']} students and {topic['items']} item(s).",
            )
    unclear = [p for p in recent if (p.get("uncertain_share") or 0) >= UNCERTAIN_SHARE]
    if unclear:
        suggest(
            "Move a microphone closer to the students.",
            f"More than {UNCERTAIN_SHARE:.0%} of speech could not be assigned to a speaker in {len(unclear)} recent session(s).",
        )
    return {
        "sessions": points,
        "suggestions": suggestions,
        "disclaimer": (
            "Speaker figures are automated estimates. Suggestions follow fixed rules on the numbers shown. "
            "They are not a rating of the teacher."
        ),
    }
