"""Observed classroom participation measurements.

These are counts and durations from the predicted timeline. They are not
judgements of attention, ability, or learning.
"""

from __future__ import annotations

import re
from typing import Any

from classroom_analytics.pipeline.replies import OUTCOME_TEXT, REPLIED, LinkSettings, link_replies
from classroom_analytics.pipeline.turns import is_counted_question, speaking_spans, spoken_turns, words_by_turn

SHORT_TURN_S = 2.0
LONG_TURN_S = 20.0
EXCHANGE_GAP_S = 4.0
ACTIVITY_PARTS = 48
PATTERN_TEXT = {
    "often": "spoke often",
    "long": "gave longer explanations",
    "short": "mainly gave short replies",
    "more_early": "spoke mostly in the first half",
    "more_late": "spoke mostly in the second half",
}
_FINISHED = re.compile(r"[.!?,;:\u2026\u0964\u061f\uff1f\u3002][\"')\]]*$")


def build_participation(result: dict[str, Any]) -> dict[str, Any]:
    timeline = [
        turn
        for turn in (result.get("timeline") or [])
        if turn.get("role") not in {"silence", "unknown", "unassigned"} and turn.get("speaker_id") != "OVERLAP"
    ]
    uncertain_turns = [
        turn
        for turn in (result.get("timeline") or [])
        if turn.get("role") in {"unknown", "unassigned"} or turn.get("speaker_id") == "OVERLAP"
    ]
    silence = [turn for turn in (result.get("timeline") or []) if turn.get("role") == "silence"]
    questions = [q for q in result.get("questions") or [] if is_counted_question(q.get("question_type"))]
    words = list(result.get("words") or [])
    turns = [
        turn
        for turn in spoken_turns(result.get("timeline") or [])
        if turn["role"] not in {"unknown", "unassigned"} and turn["speaker_id"] != "OVERLAP"
    ]
    by_speaker: dict[str, dict[str, Any]] = {}
    for turn in turns:
        speaker = str(turn["speaker_id"])
        duration = turn["speech_s"]
        row = by_speaker.setdefault(
            speaker,
            {
                "speaker_id": speaker,
                "role": turn.get("role"),
                "talk_s": 0.0,
                "turn_count": 0,
                "short_responses": 0,
                "long_responses": 0,
                "longest_turn_s": 0.0,
                "shortest_turn_s": duration,
            },
        )
        row["talk_s"] += duration
        row["turn_count"] += 1
        row["longest_turn_s"] = max(row["longest_turn_s"], duration)
        row["shortest_turn_s"] = min(row["shortest_turn_s"], duration)
        if duration <= SHORT_TURN_S:
            row["short_responses"] += 1
        if duration >= LONG_TURN_S:
            row["long_responses"] += 1
    speakers = []
    total_talk = sum(row["talk_s"] for row in by_speaker.values()) or 1.0
    for row in by_speaker.values():
        count = max(1, int(row["turn_count"]))
        speakers.append(
            {
                **row,
                "talk_s": round(float(row["talk_s"]), 3),
                "average_turn_s": round(float(row["talk_s"]) / count, 3),
                "longest_turn_s": round(float(row["longest_turn_s"]), 3),
                "shortest_turn_s": round(float(row["shortest_turn_s"]), 3),
                "participation_share": round(float(row["talk_s"]) / total_talk, 4),
            }
        )
    speakers.sort(key=lambda row: (-float(row["talk_s"]), str(row["speaker_id"])))

    responses = []
    unanswered = []
    teacher_questions = [q for q in questions if q.get("asker_role") == "teacher"]
    spans = speaking_spans(*(
        [(float(r.get("start_s") or 0), float(r.get("end_s") or 0), str(r.get("role")), r.get("speaker_id")) for r in rows]
        for rows in (timeline, words)
    ))
    settings = LinkSettings.from_env()
    teacher_questions.sort(key=lambda q: float(q.get("start_s") or 0))
    ends = [float(q.get("end_s") or q.get("start_s") or 0) for q in teacher_questions]
    links = link_replies([(float(q.get("start_s") or 0), end) for q, end in zip(teacher_questions, ends)], spans, settings)
    outcomes = dict.fromkeys(OUTCOME_TEXT, 0)
    asked_again = []
    for question, q_end, link in zip(teacher_questions, ends, links):
        judged = question.get("reply_review")  # a reviewer's answer beats the rule
        if judged == "no_reply" and link["outcome"] in REPLIED:
            link = {**link, "outcome": "no_reply_heard", "reply_s": None, "why": "a reviewer marked that nobody answered"}
        elif judged == "replied":
            link = {**link, "certainty": "confirmed", "why": "a reviewer confirmed the reply"}
            if link["outcome"] not in REPLIED:
                link.update(outcome="answered", reply_s=q_end)
        outcomes[link["outcome"]] += 1
        about = {"question_id": question.get("id"), "outcome": link["outcome"], "why": link["why"]}
        if link["outcome"] in REPLIED:
            voices = [voice for voice in link["voices"] if voice]
            responses.append(
                {
                    **about,
                    "question_start_s": question.get("start_s"),
                    "response_start_s": link["reply_s"],
                    "response_speaker_id": voices[0] if voices else None,
                    "response_speaker_ids": voices,
                    "gap_s": round(link["reply_s"] - q_end, 3),
                    "wait_s": None if link["wait_s"] is None else round(link["wait_s"], 3),
                    "certainty": link["certainty"],
                }
            )
        else:
            (asked_again if link["outcome"] == "asked_again" else unanswered).append(
                {**about, "start_s": question.get("start_s"), "text": question.get("text")}
            )

    # A quick reply is not an interruption. Count only a voice that starts at once
    # while the previous sentence is unfinished.
    interruptions = []
    grouped, _ = words_by_turn(turns, words)
    punctuated = any(_FINISHED.search(str(w.get("text") or "")) for w in words)
    for index, (prev, cur) in enumerate(zip(turns, turns[1:])):
        gap = cur["start_s"] - prev["end_s"]
        unfinished = punctuated and grouped[index] and not _FINISHED.search(str(grouped[index][-1].get("text") or "").strip())
        if prev["speaker_id"] != cur["speaker_id"] and gap < 0.15 and unfinished:
            interruptions.append(
                {
                    "start_s": cur.get("start_s"),
                    "from_speaker_id": prev.get("speaker_id"),
                    "to_speaker_id": cur.get("speaker_id"),
                    "gap_s": round(gap, 3),
                }
            )

    overlap_words = [
        {
            "text": word.get("text"),
            "start_s": word.get("start_s"),
            "speaker_id": word.get("speaker_id"),
            "overlap_speakers": word.get("overlap_speakers") or [],
        }
        for word in words
        if word.get("boundary") or word.get("speaker_id") == "UNKNOWN"
    ]
    duration = float((result.get("meta") or {}).get("duration_s") or 0)
    metrics = result.get("metrics") or {}
    replies_by: dict[str, int] = {}
    for reply in responses:
        for voice in reply["response_speaker_ids"]:
            replies_by[str(voice)] = replies_by.get(str(voice), 0) + 1
    asked_by: dict[str, int] = {}
    for question in questions:
        asked_by[str(question.get("asker_speaker_id"))] = asked_by.get(str(question.get("asker_speaker_id")), 0) + 1
    activity = _activity(turns, duration)
    students = [row for row in speakers if row["role"] == "student"]
    for row in speakers:
        voice = str(row["speaker_id"])
        row["questions_asked"] = asked_by.get(voice, 0)
        row["replies_to_teacher"] = replies_by.get(voice, 0)
        row["talk_pct_of_recording"] = round(100 * row["talk_s"] / duration, 2) if duration else None
        row["patterns"] = _patterns(row, students, activity["voices"].get(voice, [])) if row["role"] == "student" and voice != "SX" else []
    in_turns = sum(
        max(0.0, float(turn.get("end_s") or 0) - float(turn.get("start_s") or 0))
        for turn in uncertain_turns
    )
    uncertain_s = float(metrics["uncertain_s"]) if metrics.get("uncertain_s") is not None else in_turns
    accounted = (
        float(metrics.get("teacher_talk_s") or 0)
        + float(metrics.get("student_talk_s") or 0)
        + float(metrics.get("silence_s") or 0)
        + uncertain_s
    )
    # Rounding at each turn edge adds up: 2.2 s over a 49-minute lecture.
    tolerance = round(max(0.75, 0.001 * duration), 2)
    return {
        "disclaimer": (
            "Participation figures are observed speaking measurements. "
            "Low speaking time is not evidence of inattention or weak learning."
        ),
        "speakers": speakers,
        "pattern_text": PATTERN_TEXT,
        "activity": activity,
        "exchanges": _exchanges(turns),
        "question_outcomes": outcomes,
        "outcome_text": OUTCOME_TEXT,
        "reply_window_s": settings.window_s,
        "questions_followed_by_another": asked_again,
        "teacher_questions": len(teacher_questions),
        "student_questions": sum(1 for q in questions if q.get("asker_role") == "student"),
        "student_responses_to_teacher_questions": responses,
        "unanswered_teacher_questions": unanswered,
        "silence_intervals": [
            {"start_s": turn.get("start_s"), "end_s": turn.get("end_s")}
            for turn in silence
        ],
        "possible_interruptions": interruptions,
        "uncertain_or_overlapping_words": overlap_words[:80],
        "uncertain_word_count": len(overlap_words),
        "uncertain_s": round(uncertain_s, 3),
        "uncertain_turns": [
            {"start_s": turn.get("start_s"), "end_s": turn.get("end_s"), "speaker_id": turn.get("speaker_id")}
            for turn in uncertain_turns
        ],
        "duration_reconciliation": {
            "recording_s": round(duration, 3),
            "accounted_s": round(accounted, 3),
            "delta_s": round(accounted - duration, 3),
            "tolerance_s": tolerance,
            "within_tolerance": abs(accounted - duration) <= tolerance if duration else False,
        },
    }


def _activity(turns: list[dict[str, Any]], duration: float) -> dict[str, Any]:
    """Seconds each voice spoke in every part of the class. Pauses inside a turn count as part of it."""
    if duration <= 0:
        return {"part_s": 0.0, "voices": {}}
    part_s = duration / ACTIVITY_PARTS
    voices: dict[str, list[float]] = {}
    for turn in turns:
        row = voices.setdefault(str(turn["speaker_id"]), [0.0] * ACTIVITY_PARTS)
        start, end = max(0.0, turn["start_s"]), min(duration, turn["end_s"])
        for i in range(int(start / part_s), min(ACTIVITY_PARTS, int(end / part_s) + 1)):
            row[i] += max(0.0, min(end, (i + 1) * part_s) - max(start, i * part_s))
    return {"part_s": round(part_s, 3), "voices": {voice: [round(v, 1) for v in row] for voice, row in voices.items()}}


def _exchanges(turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Who speaks after whom, when less than four seconds lie between. It does not show who was meant."""
    pairs: dict[tuple[str, str], int] = {}
    kinds = {"teacher_to_student": 0, "student_to_teacher": 0, "student_to_student": 0}
    for before, after in zip(turns, turns[1:]):
        if before["speaker_id"] == after["speaker_id"] or after["start_s"] - before["end_s"] >= EXCHANGE_GAP_S:
            continue
        kind = f"{before['role']}_to_{after['role']}"
        if kind in kinds:
            kinds[kind] += 1
            pair = (str(before["speaker_id"]), str(after["speaker_id"]))
            pairs[pair] = pairs.get(pair, 0) + 1
    ranked = sorted(pairs.items(), key=lambda item: (-item[1], item[0]))
    return {**kinds, "pairs": [{"from": a, "to": b, "count": count} for (a, b), count in ranked]}


def _patterns(row: dict[str, Any], students: list[dict[str, Any]], activity: list[float]) -> list[str]:
    """How a voice took part, in neutral terms. It says nothing about attention or ability."""
    found = []
    counts = sorted(student["turn_count"] for student in students)
    middle = counts[len(counts) // 2]
    if row["turn_count"] >= 5 and len(students) > 2 and row["turn_count"] >= 1.5 * middle:
        found.append("often")
    if row["long_responses"] or row["average_turn_s"] >= 10:
        found.append("long")
    if row["turn_count"] >= 4 and row["short_responses"] >= 0.7 * row["turn_count"] and "long" not in found:
        found.append("short")
    half = len(activity) // 2
    early, late = sum(activity[:half]), sum(activity[half:])
    if early + late >= 20 and max(early, late) >= 0.8 * (early + late):
        found.append("more_early" if early > late else "more_late")
    return found
