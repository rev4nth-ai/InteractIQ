"""Anonymous speaker participation summaries. IDs are predictions, not identities."""

from __future__ import annotations

from typing import Any

from classroom_analytics.pipeline.role_metrics import is_speaker, sync_roles
from classroom_analytics.pipeline.turns import spoken_turns
from classroom_analytics.pipeline.word_corrections import QUESTION_ACTIONS, correct_question, edit_text


def build_speaker_intelligence(result: dict[str, Any]) -> dict[str, Any]:
    speakers = list(result.get("speakers") or [])
    timeline = list(result.get("timeline") or [])
    words = list(result.get("words") or [])
    duration = float((result.get("meta") or {}).get("duration_s") or 0.0)
    labels = anonymous_labels(speakers)
    all_turns = spoken_turns(timeline)
    quality = (result.get("voice_quality") or {}).get("voices") or {}
    profiles = []
    for speaker in speakers:
        speaker_id = str(speaker.get("speaker_id"))
        turns = [row for row in all_turns if row["speaker_id"] == speaker_id]
        speech_s = sum(row["speech_s"] for row in turns)
        short_turns = [row for row in turns if row["speech_s"] < 0.8]
        overlap_words = [
            word
            for word in words
            if word.get("speaker_id") == speaker_id and word.get("overlap_speakers")
        ]
        doubts = _doubts(speaker_id, str(speaker.get("role")), speech_s, len(turns), quality, labels, [r for r in timeline if r.get("speaker_id") == speaker_id])
        profiles.append(
            {
                "speaker_id": speaker_id,
                "anonymous_label": labels.get(speaker_id, speaker_id),
                "anonymous": True,
                "verified_identity": False,
                "role": speaker.get("role"),
                "talk_s": round(float(speaker.get("total_speech_s") or speech_s), 3),
                "talk_pct": round(100.0 * speech_s / duration, 2) if duration else None,
                "turn_count": len(turns),
                "short_turn_count": len(short_turns),
                "overlap_word_count": len(overlap_words),
                "doubts": doubts or [],
                "uncertain": bool(doubts)
                if doubts is not None
                else bool(short_turns or overlap_words or (result.get("speaker_review") or {}).get("separation_uncertain")),
            }
        )
    overlap_turns = _overlap_turns(words)
    changes = _speaker_changes(timeline)
    return {
        "speaker_count_predicted": len(speakers),
        "forced_speaker_count": False,
        "anonymous_ids": True,
        "verified_identities": False,
        "cross_session_identity": False,
        "profiles": profiles,
        "overlap_turns": overlap_turns,
        "speaker_changes": changes,
        "timeline": [
            {
                "start_s": row.get("start_s"),
                "end_s": row.get("end_s"),
                "speaker_id": row.get("speaker_id"),
                "anonymous_label": labels.get(str(row.get("speaker_id") or ""), row.get("speaker_id")),
                "role": row.get("role"),
            }
            for row in timeline
        ],
        "notes": [
            "Anonymous speaker IDs are automated clusters, not verified real-world identities.",
            "Student S1 in one session is not assumed to be the same person in another session.",
            "The system estimates distinguishable speakers from the recording and does not force a fixed class size.",
            "A mixed meeting recording does not provide separate participant audio tracks.",
        ],
    }


LITTLE_SPEECH_S = 10.0
SOUNDS_LIKE = 0.50
MIXED_TURNS = 0.22
UNSURE_SHARE = 0.25


def _doubts(
    speaker_id: str, role: str, speech_s: float, turns: int, quality: dict[str, Any], labels: dict[str, str], rows: list[dict[str, Any]]
) -> list[str] | None:
    """
    Reasons to check a voice by ear. An empty list means none was found, not that it is right.

    None for reports from before voices were described. Every voice was marked uncertain then,
    which told nobody where to look.
    """
    if role not in {"teacher", "student"} and quality:
        return []
    about = quality.get(speaker_id)
    if about is None:
        return ["not one person"] if speaker_id == "SX" else None
    if speaker_id == "SX":
        return ["short replies of different students"]
    doubts = []
    near = about.get("nearest_voice")
    if near and (about.get("nearest_similarity") or 0) >= SOUNDS_LIKE:
        doubts.append(f"sounds like {labels.get(str(near), near)}")
    if turns >= 4 and about.get("turns_alike") is not None and about["turns_alike"] < MIXED_TURNS:
        doubts.append("may be several people")
    if speech_s < LITTLE_SPEECH_S:
        doubts.append("little speech to compare")
    judged = [(float(r["end_s"]) - float(r["start_s"]), r.get("certainty")) for r in rows if r.get("certainty")]
    weak = sum(length for length, how in judged if how == "weak")
    if judged and weak >= UNSURE_SHARE * sum(length for length, _ in judged):
        doubts.append("many unsure turns")
    return doubts


def anonymous_labels(speakers: list[dict[str, Any]]) -> dict[str, str]:
    """Names shown to people. They contain the id, so a page and a menu always mean the same voice."""
    teachers = sum(1 for speaker in speakers if speaker.get("role") == "teacher")
    labels: dict[str, str] = {}
    for speaker in speakers:
        speaker_id = str(speaker.get("speaker_id"))
        role = speaker.get("role")
        if role == "teacher":
            labels[speaker_id] = "Teacher" if teachers == 1 else f"Teacher {speaker_id}"
        elif speaker_id == "SX":
            labels[speaker_id] = "Students not told apart"
        else:
            labels[speaker_id] = f"Student {speaker_id}" if role == "student" else f"Speaker {speaker_id}"
    return labels


def apply_corrections(result: dict[str, Any], corrections: list[dict[str, Any]]) -> dict[str, Any]:
    updated = dict(result)
    if "original_predictions" not in updated:
        updated["original_predictions"] = {
            "speakers": [dict(row) for row in (result.get("speakers") or [])],
            "timeline": [dict(row) for row in (result.get("timeline") or [])],
            "words": [
                {
                    "text": row.get("text"),
                    "start_s": row.get("start_s"),
                    "end_s": row.get("end_s"),
                    "speaker_id": row.get("speaker_id"),
                    "role": row.get("role"),
                }
                for row in (result.get("words") or [])
            ],
            "questions": [dict(row) for row in (result.get("questions") or [])],
            "metrics": dict(result.get("metrics") or {}),
        }
    speakers = [dict(row) for row in (updated.get("speakers") or [])]
    timeline = [dict(row) for row in (updated.get("timeline") or [])]
    words = [dict(row) for row in (updated.get("words") or [])]
    questions = [dict(row) for row in (updated.get("questions") or [])]
    role_by_id = {str(row.get("speaker_id")): str(row.get("role") or "unknown") for row in speakers}
    talked_before = {str(row.get("speaker_id")) for row in timeline if row.get("speaker_id")}
    uncertain_spans: list[dict[str, Any]] = list((updated.get("speaker_review") or {}).get("uncertain_spans") or [])

    for item in corrections:
        action = str(item.get("action") or "update")
        speaker_id = str(item.get("speaker_id") or "")
        new_role = item.get("role")
        new_id = str(item.get("new_speaker_id") or item.get("into_speaker_id") or "")
        if action in {"update", "set_role"} and speaker_id and new_role in {"teacher", "student"}:
            role_by_id[speaker_id] = str(new_role)
        if action in {"update", "relabel", "merge"} and speaker_id and new_id and new_id != speaker_id:
            _rename(speakers, timeline, words, speaker_id, new_id)
            for row in questions:
                if str(row.get("asker_speaker_id")) == speaker_id:
                    row["asker_speaker_id"] = new_id
            speakers = _dedupe_speakers(speakers)
            moved_role = role_by_id.pop(speaker_id, None)
            if action == "merge":
                role_by_id.setdefault(new_id, moved_role or "student")
            elif moved_role:
                # Renaming onto an existing voice joins it. That voice keeps its role.
                role_by_id.setdefault(new_id, moved_role)
        if action == "reassign_turn" and speaker_id and speaker_id != "silence":
            start = float(item.get("start_s") or 0)
            end = float(item.get("end_s") or start)
            for row in timeline:
                if (
                    row.get("role") != "silence"
                    and float(row.get("start_s") or 0) >= start - 0.01
                    and float(row.get("end_s") or 0) <= end + 0.01
                ):
                    row["speaker_id"] = speaker_id
                    row["role"] = "unknown"
            for row in words:
                if start <= 0.5 * (float(row.get("start_s") or 0) + float(row.get("end_s") or row.get("start_s") or 0)) < end:
                    row["speaker_id"] = speaker_id
            for row in questions:
                middle = 0.5 * (float(row.get("start_s") or 0) + float(row.get("end_s") or row.get("start_s") or 0))
                if start <= middle < end:
                    row["asker_speaker_id"] = speaker_id
            if is_speaker(speaker_id) and speaker_id not in role_by_id:
                role_by_id[speaker_id] = "teacher" if speaker_id == "T" else "student"
                speakers.append({"speaker_id": speaker_id, "role": role_by_id[speaker_id], "total_speech_s": 0.0})
        if action == "edit_text":
            words = edit_text(words, float(item.get("start_s") or 0), float(item.get("end_s") or 0), str(item.get("text") or ""))
        if action in QUESTION_ACTIONS:
            correct_question(questions, item, role_by_id)
        if action == "mark_uncertain":
            uncertain_spans.append(
                {
                    "start_s": item.get("start_s"),
                    "end_s": item.get("end_s"),
                    "speaker_id": item.get("speaker_id"),
                    "note": item.get("note") or "Reviewer marked this span uncertain.",
                }
            )

    # A cluster the reviewer emptied is no longer a detected speaker.
    talks_now = {str(row.get("speaker_id")) for row in timeline if row.get("speaker_id")}
    emptied = talked_before - talks_now
    updated["speakers"] = [row for row in speakers if str(row.get("speaker_id")) not in emptied]
    updated["timeline"] = timeline
    updated["words"] = words
    updated["questions"] = questions
    if any(str(item.get("action") or "update") != "mark_uncertain" for item in corrections):
        updated = sync_roles(updated, {spk: role for spk, role in role_by_id.items() if spk not in emptied})
    review = dict(updated.get("speaker_review") or {})
    review["manual_corrections_applied"] = True
    review["role_uncertain"] = True
    review["uncertain_spans"] = uncertain_spans
    notes = list(review.get("notes") or [])
    note = "A reviewer submitted speaker corrections. Original predictions are preserved for audit."
    if note not in notes:
        notes.append(note)
    review["notes"] = notes
    updated["speaker_review"] = review
    updated["speaker_intelligence"] = build_speaker_intelligence(updated)
    return updated


def _rename(
    speakers: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    words: list[dict[str, Any]],
    old_id: str,
    new_id: str,
) -> None:
    for collection in (speakers, timeline, words):
        for row in collection:
            if str(row.get("speaker_id")) == old_id:
                row["speaker_id"] = new_id


def _dedupe_speakers(speakers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for row in speakers:
        speaker_id = str(row.get("speaker_id"))
        if speaker_id not in merged:
            merged[speaker_id] = dict(row)
            continue
        merged[speaker_id]["total_speech_s"] = float(merged[speaker_id].get("total_speech_s") or 0) + float(
            row.get("total_speech_s") or 0
        )
        if row.get("role") == "teacher":
            merged[speaker_id]["role"] = "teacher"
    return list(merged.values())


def _overlap_turns(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Words that touch two voices. Whether both spoke at once cannot be told from one microphone."""
    return [
        {
            "start_s": word.get("start_s"),
            "end_s": word.get("end_s"),
            "text": word.get("text"),
            "speaker_id": word.get("speaker_id"),
            "overlap_speakers": word["overlap_speakers"],
            "uncertain": True,
        }
        for word in words
        if word.get("overlap_speakers")
    ]


def _speaker_changes(timeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
    speech = [row for row in timeline if row.get("role") != "silence" and row.get("speaker_id")]
    changes = []
    for prev, current in zip(speech, speech[1:]):
        if prev.get("speaker_id") != current.get("speaker_id"):
            changes.append(
                {
                    "at_s": current.get("start_s"),
                    "from_speaker_id": prev.get("speaker_id"),
                    "to_speaker_id": current.get("speaker_id"),
                }
            )
    return changes
