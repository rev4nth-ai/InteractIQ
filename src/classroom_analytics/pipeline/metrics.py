"""Classroom metrics + wait time (DESIGN §8.2–§8.3)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

from classroom_analytics.pipeline.accounting import union_s
from classroom_analytics.pipeline.questions import Question
from classroom_analytics.pipeline.timeline import SpeakerSegment, speaker_totals
from classroom_analytics.pipeline.replies import REPLIED, link_replies
from classroom_analytics.pipeline.turns import is_counted_question, speaking_spans
from classroom_analytics.pipeline.vad import VadSegment


@dataclass
class ClassroomMetrics:
    teacher_talk_pct: float
    student_talk_pct: float
    silence_pct: float
    teacher_talk_s: float
    student_talk_s: float
    silence_s: float
    num_distinct_students: int
    questions_teacher: int
    questions_student: int
    longest_uninterrupted_teacher_s: float
    wait_time_avg_s: float | None
    teacher_questions_unanswered: int
    uncertain_s: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def _clip_overlap_merge(segments: list[SpeakerSegment]) -> list[SpeakerSegment]:
    """Ensure non-overlapping speech by keeping earlier segment on conflicts."""
    if not segments:
        return []
    ordered = sorted(segments, key=lambda s: (s.start_s, s.end_s))
    out: list[SpeakerSegment] = [ordered[0]]
    for seg in ordered[1:]:
        prev = out[-1]
        if seg.start_s >= prev.end_s:
            out.append(seg)
        elif seg.end_s > prev.end_s and seg.speaker_id == prev.speaker_id:
            out[-1] = SpeakerSegment(prev.speaker_id, prev.start_s, seg.end_s)
        elif seg.start_s < prev.end_s:
            # truncate
            if seg.end_s > prev.end_s:
                out.append(SpeakerSegment(seg.speaker_id, prev.end_s, seg.end_s))
    return out


def without_overlaps(segments: list[SpeakerSegment], duration_s: float) -> list[SpeakerSegment]:
    """The timeline as it is shown: no second is given to two voices or lies after the end."""
    inside = [SpeakerSegment(s.speaker_id, max(0.0, s.start_s), min(duration_s, s.end_s)) for s in segments]
    return [s for s in _clip_overlap_merge([s for s in inside if s.end_s > s.start_s]) if s.end_s > s.start_s]


def longest_teacher_stretch(
    segments: list[SpeakerSegment],
    teacher_id: str,
    *,
    gap_tol_s: float = 0.5,
) -> float:
    teacher_segs = sorted(
        [s for s in segments if s.speaker_id == teacher_id],
        key=lambda s: s.start_s,
    )
    if not teacher_segs:
        return 0.0
    best = 0.0
    run_start = teacher_segs[0].start_s
    run_end = teacher_segs[0].end_s
    for seg in teacher_segs[1:]:
        if seg.start_s - run_end <= gap_tol_s:
            run_end = max(run_end, seg.end_s)
        else:
            best = max(best, run_end - run_start)
            run_start, run_end = seg.start_s, seg.end_s
    best = max(best, run_end - run_start)
    return best


def compute_wait_times(
    questions: list[Question],
    segments: list[SpeakerSegment],
    role_map: dict[str, str],
    words: Iterable[tuple[float, float, str | None]] = (),
) -> tuple[float | None, int, list[float]]:
    """
    Average wait before a student replies, and how many questions got no reply.

    Both use ``link_replies``, the same rule as the participation section. ``words`` are
    ``(start_s, end_s, speaker_id)``. A question that the teacher followed at once with
    another one is not "without a reply": the class answers the last of them.
    """

    def spoken(rows: Iterable[tuple[float, float, str | None]]) -> list[tuple[float, float, str, str | None]]:
        return [(start, end, role_map.get(str(voice), "unknown"), voice) for start, end, voice in rows]

    spans = speaking_spans(spoken((s.start_s, s.end_s, s.speaker_id) for s in segments), spoken(words))
    asked = sorted((q.start_s, q.end_s) for q in questions if q.asker_role == "teacher" and is_counted_question(q.question_type))
    links = link_replies(asked, spans)
    waits = [link["wait_s"] for link in links if link["wait_s"] is not None]
    unanswered = sum(link["outcome"] not in REPLIED and link["outcome"] != "asked_again" for link in links)
    return (sum(waits) / len(waits) if waits else None), unanswered, waits


def silence_from_vad(
    vad_segments: list[VadSegment],
    duration_s: float,
) -> float:
    speech = sum(max(0.0, s.end_s - s.start_s) for s in vad_segments)
    speech = min(speech, duration_s)
    return max(0.0, duration_s - speech)


def compute_metrics(
    segments: list[SpeakerSegment],
    role_map: dict[str, str],
    questions: list[Question],
    *,
    duration_s: float,
    vad_segments: list[VadSegment] | None = None,
    silence_s: float | None = None,
    min_student_s: float = 3.0,
    gap_tol_s: float = 0.5,
    words: Iterable[tuple[float, float, str | None]] = (),
) -> ClassroomMetrics:
    segs = without_overlaps(segments, duration_s)
    totals = speaker_totals(segs)

    teacher_id = next((s for s, r in role_map.items() if r == "teacher"), None)
    teacher_s = totals.get(teacher_id, 0.0) if teacher_id else 0.0
    student_s = sum(
        dur for spk, dur in totals.items() if role_map.get(spk) == "student"
    )

    # Talk time is what the timeline shows, second for second. It used to be scaled to fit the
    # speech detector, which bridges pauses differently, and then the summary disagreed with
    # the table of speakers. Silence is now the time that neither of them calls speech, and
    # detected speech without a voice is uncertain, so the parts always add up.
    dur = duration_s if duration_s > 0 else 1.0
    quiet = max(0.0, duration_s - sum(totals.values()))
    if silence_s is not None:
        silence_s = max(0.0, min(float(silence_s), quiet))
    elif vad_segments is not None:
        spans = [(s.start_s, s.end_s) for s in segs] + [(s.start_s, s.end_s) for s in vad_segments]
        silence_s = max(0.0, duration_s - union_s(spans, duration_s))
    else:
        silence_s = quiet
    uncertain_s = max(0.0, duration_s - teacher_s - student_s - silence_s)

    teacher_pct = 100.0 * teacher_s / dur
    student_pct = 100.0 * student_s / dur
    silence_pct = 100.0 * silence_s / dur

    distinct_students = sum(
        1
        for spk, role in role_map.items()
        if role == "student" and spk != "SX" and totals.get(spk, 0.0) >= min_student_s
    )

    counted = [q for q in questions if is_counted_question(q.question_type)]
    q_t = sum(1 for q in counted if q.asker_role == "teacher")
    q_s = sum(1 for q in counted if q.asker_role == "student")

    longest = (
        longest_teacher_stretch(segs, teacher_id, gap_tol_s=gap_tol_s)
        if teacher_id
        else 0.0
    )
    wait_avg, unanswered, _ = compute_wait_times(questions, segs, role_map, words)

    return ClassroomMetrics(
        teacher_talk_pct=round(teacher_pct, 3),
        student_talk_pct=round(student_pct, 3),
        silence_pct=round(silence_pct, 3),
        teacher_talk_s=round(teacher_s, 3),
        student_talk_s=round(student_s, 3),
        silence_s=round(silence_s, 3),
        num_distinct_students=int(distinct_students),
        questions_teacher=int(q_t),
        questions_student=int(q_s),
        longest_uninterrupted_teacher_s=round(longest, 3),
        wait_time_avg_s=None if wait_avg is None else round(wait_avg, 3),
        teacher_questions_unanswered=int(unanswered),
        uncertain_s=round(float(uncertain_s), 3),
    )


def build_role_timeline(
    segments: list[SpeakerSegment],
    role_map: dict[str, str],
    *,
    duration_s: float,
    vad_segments: list[VadSegment] | None = None,
) -> list[dict]:
    """Timeline rows with teacher/student/silence for provisional JSON."""
    rows: list[dict] = []
    segs = without_overlaps(segments, duration_s)
    cursor = 0.0
    for seg in sorted(segs, key=lambda s: s.start_s):
        if seg.start_s > cursor:
            rows.append(
                {
                    "start_s": round(cursor, 3),
                    "end_s": round(seg.start_s, 3),
                    "speaker_id": None,
                    "role": "silence",
                }
            )
        if seg.speaker_id == "OVERLAP":
            role = "unknown"
        else:
            role = role_map.get(seg.speaker_id, "unknown")
            if role not in {"teacher", "student", "unassigned", "unknown"}:
                role = "unknown"
        rows.append(
            {
                "start_s": round(seg.start_s, 3),
                "end_s": round(seg.end_s, 3),
                "speaker_id": seg.speaker_id,
                "role": role,
            }
        )
        cursor = max(cursor, seg.end_s)
    if cursor < duration_s:
        rows.append(
            {
                "start_s": round(cursor, 3),
                "end_s": round(duration_s, 3),
                "speaker_id": None,
                "role": "silence",
            }
        )
    return rows
