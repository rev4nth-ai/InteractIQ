"""Timestamp-based word → speaker assignment (DESIGN §7)."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.voice_turns import GROUP_ID, UNCLEAR_ID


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
    silence_eps_s: float = 0.85,
    teacher_id: str | None = None,
) -> list[AssignedWord]:
    """
    Attach every word to a speaker.

    - Non-boundary: midpoint speaker.
    - Boundary / straddling: majority temporal overlap. Ties and weak majorities
      stay uncertain instead of being forced onto the teacher.
    - Missing or non-positive word spans fall back to the timestamp speaker and
      are marked as a phrase-level limitation.
    - Silence gaps: nearest segment within eps, else UNKNOWN.
    """
    ordered = sorted(segments, key=lambda s: s.start_s)
    out: list[AssignedWord] = []
    teacher_id = teacher_id or next(
        (spk for spk, role in role_map.items() if role == "teacher"), None
    )

    for w in words:
        if w.end_s <= w.start_s:
            spk = _speaker_at(w.start_s, ordered) or _nearest_speaker(
                w.start_s, ordered, eps=silence_eps_s
            ) or "UNKNOWN"
            if spk == "OVERLAP":
                spk = "UNKNOWN"
            role = role_map.get(spk, "unknown")
            if spk == "UNKNOWN" or role not in {"teacher", "student", "unassigned", "unknown"}:
                role = "unknown"
            out.append(
                AssignedWord(
                    text=w.text,
                    start_s=w.start_s,
                    end_s=w.end_s,
                    language=w.language,
                    speaker_id=spk,
                    role=role,
                    boundary=True,
                    assignment_rule="phrase_timestamp_fallback",
                )
            )
            continue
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
            # Majority temporal overlap. A tie is not given to the teacher.
            max_dur = max(ov[s] for s in speakers_in)
            cands = [s for s in speakers_in if abs(ov[s] - max_dur) < 1e-9]
            if len(cands) == 1:
                spk = cands[0]
            else:
                mid_spk = _speaker_at(mid, ordered)
                if mid_spk in cands:
                    spk = mid_spk
                else:
                    spk = sorted(cands)[0]
            word_dur = max(1e-6, w.end_s - w.start_s)
            if max_dur < 0.6 * word_dur or len(cands) > 1:
                rule = "uncertain_overlap"
                spk = "UNKNOWN" if len(cands) > 1 and max_dur < 0.55 * word_dur else spk
            else:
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

        if spk == "OVERLAP":
            spk = "UNKNOWN"
            rule = "uncertain_overlap"
            boundary = True
        role = role_map.get(spk, "unknown")
        if spk == "UNKNOWN" or role not in {"teacher", "student", "unassigned", "unknown"}:
            role = "unknown"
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


SENTENCE_END = re.compile(r"[.!?\u2026\u0964\u061f\uff1f\u3002][\"')\]]*$")
SENTENCE_GAP_S = 1.2
SENTENCE_SHARE = 0.7
MAX_EDGE_WORDS = 4


def sentence_groups(words: Sequence[AssignedWord], *, gap_s: float = SENTENCE_GAP_S) -> list[list[int]]:
    """Word positions of each sentence. A sentence ends at its punctuation or a long pause."""
    groups: list[list[int]] = []
    current: list[int] = []
    for i, word in enumerate(words):
        if current and word.start_s - words[current[-1]].end_s > gap_s:
            groups.append(current)
            current = []
        current.append(i)
        if SENTENCE_END.search(word.text.strip()):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def keep_sentences_together(
    words: list[AssignedWord], segments: list[SpeakerSegment]
) -> tuple[list[AssignedWord], list[SpeakerSegment], int]:
    """
    Give a sentence to one speaker when only a few words at its edges went to another.

    Voices are compared in 1.5 s windows, so a change of speaker can land a few words early
    or late. Punctuation shows where the sentence really started or ended. The speaker of
    at least 70% of the words takes up to four stray words on each side, and the timeline
    follows. Two real speakers rarely share a sentence, and a clear split is left alone.
    """
    out = list(words)
    painted = sorted(segments, key=lambda s: s.start_s)
    moved = 0
    for group in sentence_groups(words):
        counts = Counter(words[i].speaker_id for i in group)
        speaker, held = counts.most_common(1)[0]
        if len(counts) < 2 or speaker == "UNKNOWN" or held < 3 or held < SENTENCE_SHARE * len(group):
            continue
        own = [k for k, i in enumerate(group) if words[i].speaker_id == speaker]
        first, last = own[0], own[-1]
        if first > MAX_EDGE_WORDS or len(group) - 1 - last > MAX_EDGE_WORDS:
            continue
        stray = [k for k, i in enumerate(group) if words[i].speaker_id != speaker and (not first < k < last or words[i].speaker_id == "UNKNOWN")]
        if not stray:
            continue
        role = words[group[first]].role
        for k in stray:
            out[group[k]] = replace(words[group[k]], speaker_id=speaker, role=role, assignment_rule="same_sentence")
        moved += len(stray)
        if stray[0] < first:
            painted = _repaint(painted, words[group[stray[0]]].start_s, words[group[first]].start_s, speaker)
        if stray[-1] > last:
            painted = _repaint(painted, words[group[last]].end_s, words[group[stray[-1]]].end_s, speaker)
    return out, _drop_silent_slivers(painted, segments, out), moved


def _repaint(segments: list[SpeakerSegment], start_s: float, end_s: float, speaker_id: str) -> list[SpeakerSegment]:
    """Hand the time from ``start_s`` to ``end_s`` to one speaker."""
    if end_s <= start_s:
        return segments
    pieces: list[SpeakerSegment] = []
    for seg in segments:
        if seg.end_s <= start_s or seg.start_s >= end_s:
            pieces.append(seg)
            continue
        if seg.start_s < start_s:
            pieces.append(SpeakerSegment(seg.speaker_id, seg.start_s, start_s))
        if seg.end_s > end_s:
            pieces.append(SpeakerSegment(seg.speaker_id, end_s, seg.end_s))
    pieces.append(SpeakerSegment(speaker_id, start_s, end_s))
    return _join(pieces)


def _join(segments: list[SpeakerSegment]) -> list[SpeakerSegment]:
    out: list[SpeakerSegment] = []
    for seg in sorted(segments, key=lambda s: s.start_s):
        if out and out[-1].speaker_id == seg.speaker_id and seg.start_s - out[-1].end_s <= 0.02:
            out[-1] = SpeakerSegment(seg.speaker_id, out[-1].start_s, max(out[-1].end_s, seg.end_s))
        else:
            out.append(seg)
    return out


def _drop_silent_slivers(
    segments: list[SpeakerSegment], before: list[SpeakerSegment], words: list[AssignedWord]
) -> list[SpeakerSegment]:
    """What is left of a turn that lost all its words goes to the neighbour it touches."""
    known = {(s.speaker_id, s.start_s, s.end_s) for s in before}
    middles = [(0.5 * (w.start_s + w.end_s), w.speaker_id) for w in words]
    out = list(segments)
    for i, seg in enumerate(segments):
        if (seg.speaker_id, seg.start_s, seg.end_s) in known or seg.duration_s >= 1.5:
            continue
        if any(seg.start_s <= t < seg.end_s and spk == seg.speaker_id for t, spk in middles):
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(segments) and min(abs(segments[j].end_s - seg.start_s), abs(segments[j].start_s - seg.end_s)) <= 0.02:
                out[i] = SpeakerSegment(segments[j].speaker_id, seg.start_s, seg.end_s)
                break
    return _join(out)


HESITATIONS = frozenset({"um", "uh", "uhm", "er", "erm", "ah", "oh", "mm", "hmm", "mhm", "hm"})
SOUND_TURN_S = 1.0


def is_real_word(word: AssignedWord) -> bool:
    return re.sub(r"\W", "", word.text.lower()) not in HESITATIONS


def group_sounds_to_unclear(
    words: list[AssignedWord], segments: list[SpeakerSegment]
) -> tuple[list[AssignedWord], list[SpeakerSegment]]:
    """A piece of the group "students not told apart" without one real word may be a cough. Credit it to nobody."""
    said = [0.5 * (w.start_s + w.end_s) for w in words if w.speaker_id == GROUP_ID and is_real_word(w)]
    empty = [s for s in segments if s.speaker_id == GROUP_ID and not any(s.start_s <= t < s.end_s for t in said)]
    if not empty:
        return words, segments
    gone = {(s.start_s, s.end_s) for s in empty}
    segments = [replace(s, speaker_id=UNCLEAR_ID) if s.speaker_id == GROUP_ID and (s.start_s, s.end_s) in gone else s for s in segments]
    words = [
        replace(w, speaker_id=UNCLEAR_ID, role="unknown") if w.speaker_id == GROUP_ID and any(a <= 0.5 * (w.start_s + w.end_s) < b for a, b in gone) else w
        for w in words
    ]
    return words, segments


def voices_without_speech(words: list[AssignedWord], segments: list[SpeakerSegment], role_map: dict[str, str]) -> list[str]:
    """
    "Students" that are only short sounds, such as a teacher's own "um", a cough, or a chair.

    Such a voice has turns under a second on average and less than one real word in each. A
    quiet student who was not understood speaks for longer, and stays a student.
    """
    found = []
    for voice in sorted(v for v, role in role_map.items() if role == "student" and v != GROUP_ID):
        turns = [s for s in segments if s.speaker_id == voice]
        real = sum(1 for w in words if w.speaker_id == voice and is_real_word(w))
        if len(turns) >= 3 and sum(s.duration_s for s in turns) / len(turns) < SOUND_TURN_S and real < len(turns):
            found.append(voice)
    return found
