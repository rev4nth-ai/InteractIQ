"""Recompute role-dependent report numbers after a role or speaker change.

Microphone review and reviewer corrections both edit the timeline. The headline
metrics have to follow that edit, using the same definitions as the pipeline.
Overlapping and unknown speech is never credited to a teacher or a student.
"""

from __future__ import annotations

from typing import Any

from classroom_analytics.pipeline.metrics import compute_metrics
from classroom_analytics.pipeline.questions import Question, _question_type
from classroom_analytics.pipeline.timeline import SpeakerSegment

NON_SPEAKER_IDS = frozenset({"OVERLAP", "UNKNOWN"})
ROLES = frozenset({"teacher", "student", "unassigned", "unknown"})


def is_speaker(speaker_id: Any) -> bool:
    return bool(speaker_id) and str(speaker_id) not in NON_SPEAKER_IDS


def sync_roles(result: dict[str, Any], role_by_id: dict[str, str]) -> dict[str, Any]:
    """Return a copy whose timeline, words, questions, and metrics match ``role_by_id``."""

    def role_for(speaker_id: Any) -> str:
        if not is_speaker(speaker_id):
            return "unknown"
        role = role_by_id.get(str(speaker_id), "unknown")
        return role if role in ROLES else "unknown"

    updated = dict(result)
    timeline = []
    for turn in result.get("timeline") or []:
        item = dict(turn)
        if item.get("role") != "silence" and item.get("speaker_id"):
            item["role"] = role_for(item["speaker_id"])
        timeline.append(item)
    updated["timeline"] = timeline

    words = []
    for word in result.get("words") or []:
        item = dict(word)
        if item.get("speaker_id"):
            item["role"] = role_for(item["speaker_id"])
        words.append(item)
    updated["words"] = words

    questions = []
    for question in result.get("questions") or []:
        item = dict(question)
        role = role_for(item.get("asker_speaker_id"))
        if role == "unassigned":
            role = "unknown"
        if item.get("asker_role") != role and item.get("question_type") and not item.get("review"):
            item["question_type"], item["confidence"] = _question_type(str(item.get("text") or ""), role)
        item["asker_role"] = role
        questions.append(item)
    updated["questions"] = questions

    talk: dict[str, float] = {}
    for turn in timeline:
        if turn.get("role") != "silence" and is_speaker(turn.get("speaker_id")):
            speaker_id = str(turn["speaker_id"])
            talk[speaker_id] = talk.get(speaker_id, 0.0) + _duration(turn)
    speakers = []
    for speaker in result.get("speakers") or []:
        item = dict(speaker)
        speaker_id = str(item.get("speaker_id"))
        item["role"] = role_for(speaker_id)
        if speaker_id in talk:
            item["total_speech_s"] = round(talk[speaker_id], 3)
        speakers.append(item)
    updated["speakers"] = speakers

    updated["metrics"] = _metrics(updated, role_by_id)
    return updated


def recount(result: dict[str, Any]) -> dict[str, Any]:
    """Take every talk time from the timeline again. Roles, questions, and words stay as they are."""
    updated = dict(result)
    talk: dict[str, float] = {}
    for turn in updated.get("timeline") or []:
        if turn.get("role") != "silence" and turn.get("speaker_id"):
            talk[str(turn["speaker_id"])] = talk.get(str(turn["speaker_id"]), 0.0) + _duration(turn)
    updated["speakers"] = [
        {**speaker, "total_speech_s": round(talk.get(str(speaker.get("speaker_id")), 0.0), 3)} for speaker in result.get("speakers") or []
    ]
    updated["questions"] = list(result.get("questions") or [])
    updated["metrics"] = _metrics(updated, {str(s.get("speaker_id")): str(s.get("role") or "unknown") for s in updated["speakers"]})
    return updated


def _duration(turn: dict[str, Any]) -> float:
    return max(0.0, float(turn.get("end_s") or 0) - float(turn.get("start_s") or 0))


def _metrics(result: dict[str, Any], role_by_id: dict[str, str]) -> dict[str, Any]:
    timeline = result["timeline"]
    metrics = dict(result.get("metrics") or {})
    duration_s = float((result.get("meta") or {}).get("duration_s") or 0) or max(
        (float(turn.get("end_s") or 0) for turn in timeline), default=0.0
    )
    # A reviewer may mark two clusters as the teacher. The pipeline metrics expect
    # one teacher id, so all teacher clusters are counted under the same id here.
    teachers = sorted(spk for spk, role in role_by_id.items() if role == "teacher" and is_speaker(spk))
    merged = {spk: teachers[0] for spk in teachers}
    segments = [
        SpeakerSegment(
            merged.get(str(turn["speaker_id"]), str(turn["speaker_id"])),
            float(turn.get("start_s") or 0),
            float(turn.get("end_s") or 0),
        )
        for turn in timeline
        if turn.get("role") != "silence" and turn.get("speaker_id")
    ]
    role_map = {spk: role for spk, role in role_by_id.items() if spk not in merged or spk == merged[spk]}
    role_map.update({spk: "unknown" for spk in NON_SPEAKER_IDS})
    questions = [
        Question(
            id=str(q.get("id") or ""),
            text=str(q.get("text") or ""),
            start_s=float(q.get("start_s") or 0),
            end_s=float(q.get("end_s") or q.get("start_s") or 0),
            asker_speaker_id=str(q.get("asker_speaker_id") or "UNKNOWN"),
            asker_role=str(q.get("asker_role") or "unknown"),
            method=str(q.get("method") or "text"),
            question_type=str(q.get("question_type") or "unclear"),
        )
        for q in result["questions"]
    ]
    silence = metrics.get("silence_s")
    fresh = compute_metrics(
        segments,
        role_map,
        questions,
        duration_s=duration_s,
        silence_s=float(silence) if silence is not None else None,
        words=[
            (float(w.get("start_s") or 0), float(w.get("end_s") or 0), merged.get(str(w["speaker_id"]), str(w["speaker_id"])))
            for w in result.get("words") or []
            if w.get("speaker_id")
        ],
    ).to_dict()
    metrics.update(fresh)
    # The teacher-first figure describes the automated labels that were just changed.
    metrics.pop("teacher_talk_s_independent", None)
    metrics["teacher_questions"] = fresh["questions_teacher"]
    metrics["student_questions"] = fresh["questions_student"]
    metrics["num_students"] = fresh["num_distinct_students"]
    metrics["longest_teacher_stretch_s"] = fresh["longest_uninterrupted_teacher_s"]
    metrics["avg_wait_time_s"] = fresh["wait_time_avg_s"]
    return metrics
