"""Where every second of a recording went. All parts of a report use this one account.

Each second belongs to exactly one part, so the parts always add up to the recording:

- teacher, student: the timeline gives it to a voice with that role
- other_voice:      a voice that is not part of the class, such as a licence announcement
- overlap:          two voices that could not be told apart
- unnamed:          speech was detected, but no voice could be given to it
- silence:          no speech was detected

Overlapping speech is a part of its own. It is never added to the teacher or to students.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

PARTS = ("teacher", "student", "other_voice", "overlap", "unnamed", "silence")
# Figures are stored to the millisecond, so a sum over many turns may differ a little.
TOLERANCE_S = 0.5


def union_s(spans: Iterable[tuple[float, float]], limit_s: float) -> float:
    """Seconds covered by at least one span between 0 and ``limit_s``."""
    total, reached = 0.0, 0.0
    for start, end in sorted((max(0.0, a), min(limit_s, b)) for a, b in spans):
        if end > reached:
            total += end - max(start, reached)
            reached = end
    return total


def part_of(row: dict[str, Any]) -> str:
    if row.get("speaker_id") == "OVERLAP":
        return "overlap"
    role = row.get("role")
    return {"teacher": "teacher", "student": "student", "unassigned": "other_voice", "silence": "silence"}.get(str(role), "unnamed")


def talk_account(result: dict[str, Any]) -> dict[str, Any]:
    """The account of one report, and whether every section agrees with it."""
    timeline = result.get("timeline") or []
    metrics = result.get("metrics") or {}
    duration = float((result.get("meta") or {}).get("duration_s") or 0) or max((float(r.get("end_s") or 0) for r in timeline), default=0.0)
    parts = dict.fromkeys(PARTS, 0.0)
    by_voice: dict[str, float] = {}
    for row in timeline:
        length = max(0.0, float(row.get("end_s") or 0) - float(row.get("start_s") or 0))
        part = part_of(row)
        if part == "silence":
            continue
        parts[part] += length
        by_voice[str(row.get("speaker_id"))] = by_voice.get(str(row.get("speaker_id")), 0.0) + length
    quiet = max(0.0, duration - sum(parts.values()))
    # The speech detector can hear speech where the timeline has none. That time is not silence.
    silence = quiet if metrics.get("silence_s") is None else min(quiet, float(metrics["silence_s"]))
    parts["silence"] = silence
    parts["unnamed"] += quiet - silence

    checks: list[dict[str, Any]] = []

    def compare(name: str, shown: Any, expected: float) -> None:
        if shown is not None:
            checks.append({"name": name, "shown_s": round(float(shown), 3), "timeline_s": round(expected, 3), "ok": abs(float(shown) - expected) <= TOLERANCE_S})

    compare("Teacher talk in the summary", metrics.get("teacher_talk_s"), parts["teacher"])
    compare("Student talk in the summary", metrics.get("student_talk_s"), parts["student"])
    compare("Silence in the summary", metrics.get("silence_s"), parts["silence"])
    compare("Speech without a named speaker", metrics.get("uncertain_s"), parts["other_voice"] + parts["overlap"] + parts["unnamed"])
    for row in result.get("speakers") or []:
        compare(f"Talk time of {row.get('speaker_id')}", row.get("total_speech_s"), by_voice.get(str(row.get("speaker_id")), 0.0))
    for row in (result.get("participation") or {}).get("speakers") or []:
        compare(f"Participation of {row.get('speaker_id')}", row.get("talk_s"), by_voice.get(str(row.get("speaker_id")), 0.0))
    total = sum(parts.values())
    compare("All parts together", total, duration)
    return {
        "recording_s": round(duration, 3),
        "parts_s": {name: round(value, 3) for name, value in parts.items()},
        "parts_pct": {name: round(100 * value / duration, 4) if duration else 0.0 for name, value in parts.items()},
        "accounted_s": round(total, 3),
        "consistent": all(check["ok"] for check in checks),
        "disagreements": [check for check in checks if not check["ok"]],
        "checked": len(checks),
    }
