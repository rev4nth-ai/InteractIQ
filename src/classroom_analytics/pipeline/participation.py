"""Observed classroom participation measurements.

These are counts and durations from the predicted timeline. They are not
judgements of attention, ability, or learning.
"""

from __future__ import annotations

import re
from typing import Any

from classroom_analytics.pipeline.turns import find_reply, is_counted_question, speaking_spans, spoken_turns, words_by_turn

SHORT_TURN_S = 2.0
LONG_TURN_S = 20.0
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
            },
        )
        row["talk_s"] += duration
        row["turn_count"] += 1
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
    speaker_at = {start: voice for start, _, role, voice in reversed(spans) if role == "student"}
    for question in teacher_questions:
        q_end = float(question.get("end_s") or question.get("start_s") or 0)
        reply_s, wait_s = find_reply(q_end, spans)
        if reply_s is None:
            unanswered.append(
                {
                    "question_id": question.get("id"),
                    "start_s": question.get("start_s"),
                    "text": question.get("text"),
                }
            )
        else:
            responses.append(
                {
                    "question_id": question.get("id"),
                    "question_start_s": question.get("start_s"),
                    "response_start_s": reply_s,
                    "response_speaker_id": speaker_at.get(reply_s),
                    "gap_s": round(reply_s - q_end, 3),
                    "wait_s": None if wait_s is None else round(wait_s, 3),
                }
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
