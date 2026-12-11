"""Timestamp-based word → speaker assignment (DESIGN §7)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.timeline import SpeakerSegment


@dataclass
class AssignedWord:
    text: str
    start_s: float
    end_s: float
    language: str
    speaker_id: str
    role: str
    boundary: bool = False
    overlap_speakers: list[str] | None = None
    assignment_rule: str = "midpoint"

    def to_dict(self) -> dict:
        d = asdict(self)
        if not self.boundary:
            d.pop("overlap_speakers", None)
        return d


def _speaker_at(t: float, segments: list[SpeakerSegment]) -> str | None:
    for seg in segments:
        if seg.start_s <= t < seg.end_s:
            return seg.speaker_id
        # include exact end of last touching segment
        if abs(t - seg.end_s) < 1e-9 and seg.start_s <= t:
            return seg.speaker_id
    return None


def _overlap_durations(
    start_s: float,
    end_s: float,
    segments: list[SpeakerSegment],
) -> dict[str, float]:
    ov: dict[str, float] = {}
    for seg in segments:
        a = max(start_s, seg.start_s)
        b = min(end_s, seg.end_s)
        if b > a:
            ov[seg.speaker_id] = ov.get(seg.speaker_id, 0.0) + (b - a)
    return ov


def _nearest_speaker(
    t: float,
    segments: list[SpeakerSegment],
    *,
    eps: float = 0.25,
) -> str | None:
    best: str | None = None
    best_d = float("inf")
    for seg in segments:
        if seg.start_s <= t <= seg.end_s:
            return seg.speaker_id
        if t < seg.start_s:
            d = seg.start_s - t
        else:
            d = t - seg.end_s
        if d < best_d:
            best_d = d
            best = seg.speaker_id
    if best is not None and best_d <= eps:
        return best
    return None


def assign_words(
    words: list[Word],
    segments: list[SpeakerSegment],
    role_map: dict[str, str],
    *,
    silence_eps_s: float = 0.55,
    teacher_id: str | None = None,
) -> list[AssignedWord]:
    """
    Attach every word to a speaker.

    - Non-boundary: midpoint speaker.
    - Boundary / straddling: majority overlap duration; ties → midpoint,
      then teacher preference, then lexical speaker_id order.
    - Silence gaps: nearest segment within eps (Phase 10: wider default so
      brief VAD gaps do not mark teacher words as UNKNOWN/silence), else UNKNOWN.
    """
    ordered = sorted(segments, key=lambda s: s.start_s)
    out: list[AssignedWord] = []
    teacher_id = teacher_id or next(
        (spk for spk, role in role_map.items() if role == "teacher"), None
    )

    for w in words:
        mid = 0.5 * (w.start_s + w.end_s)
        ov = _overlap_durations(w.start_s, w.end_s, ordered)
        speakers_in = [spk for spk, d in ov.items() if d > 1e-9]
        boundary = len(speakers_in) > 1

        if not speakers_in:
            spk = _nearest_speaker(mid, ordered, eps=silence_eps_s) or "UNKNOWN"
            rule = "nearest_or_unknown"
            boundary = False
            overlap_list = None
        elif boundary:
            # majority overlap
            max_dur = max(ov[s] for s in speakers_in)
            cands = [s for s in speakers_in if abs(ov[s] - max_dur) < 1e-9]
            if len(cands) == 1:
                spk = cands[0]
            else:
                mid_spk = _speaker_at(mid, ordered)
                if mid_spk in cands:
                    spk = mid_spk
                elif teacher_id is not None and teacher_id in cands:
                    spk = teacher_id
                else:
                    spk = sorted(cands)[0]
            rule = "majority_overlap"
            overlap_list = sorted(speakers_in)
        else:
            spk = speakers_in[0]
            rule = "midpoint"
            # verify midpoint agrees; still fine
            mid_spk = _speaker_at(mid, ordered)
            if mid_spk is not None:
                spk = mid_spk
            overlap_list = None

        role = role_map.get(spk, "unknown" if spk == "UNKNOWN" else "student")
        if role not in {"teacher", "student", "unassigned", "unknown"}:
            role = "student"
        out.append(
            AssignedWord(
                text=w.text,
                start_s=w.start_s,
                end_s=w.end_s,
                language=w.language,
                speaker_id=spk,
                role=role,
                boundary=boundary,
                overlap_speakers=overlap_list,
                assignment_rule=rule,
            )
        )
        # Keep role as teacher/student only in schema; UNKNOWN role → student-looking
        # but speaker_id stays UNKNOWN. Schema wants role enum teacher|student —
        # for UNKNOWN words use role "student" is wrong. Schema says role on words
        # is string; provisional example uses teacher/student. Use "unknown" string
        # is ok for our schema (not strictly enum on words.role).
        if spk == "UNKNOWN":
            out[-1].role = "unknown"
    return out
