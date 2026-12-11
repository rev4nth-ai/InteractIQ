"""
Evidence-based teacher identification (DESIGN §6).

Not allowed as the sole untested rule: "biggest cluster".
Rules:
  T1 — talk-share + early floor
  T2 — questions / classroom lexicon from transcript (+ talk-share)
  T1+T2 — T1 primary; T2 breaks near-ties
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.timeline import SpeakerSegment, speaker_totals

TeacherRule = Literal["T1", "T2", "T1+T2"]

_TEACHER_LEXICON = re.compile(
    r"\b(everyone|everybody|class|boys and girls|please open|today we|"
    r"homework|listen carefully|raise your hand|turn to page|good morning|"
    r"all right class|let us begin|let's begin)\b",
    re.I,
)
_BACKCHANNEL = re.compile(r"^\s*(yeah|yes|yep|ok|okay|mm+|uh-?huh|right)\s*[.!]?\s*$", re.I)
# OCW / podcast bumpers and license reads — not classroom teacher evidence.
_BUMPER_LEXICON = re.compile(
    r"\b(creative commons|opencourseware|open courseware|ocw\.mit|donate|"
    r"donation|sponsor message|this episode is brought to you|"
    r"support will help|educational resources for free)\b",
    re.I,
)


@dataclass
class TeacherDecision:
    teacher_speaker_id: str
    role_map: dict[str, str]  # speaker_id -> teacher|student|unassigned
    rule: str
    scores_t1: dict[str, float] = field(default_factory=dict)
    scores_t2: dict[str, float] = field(default_factory=dict)
    evidence: dict[str, dict[str, float]] = field(default_factory=dict)
    confidence: float = 1.0


def _normalize(values: dict[str, float]) -> dict[str, float]:
    if not values:
        return {}
    m = max(values.values())
    if m <= 0:
        return {k: 0.0 for k in values}
    return {k: v / m for k, v in values.items()}


def talk_share(segments: list[SpeakerSegment]) -> dict[str, float]:
    totals = speaker_totals(segments)
    total = sum(totals.values()) or 1.0
    return {spk: dur / total for spk, dur in totals.items()}


def early_floor(
    segments: list[SpeakerSegment],
    *,
    early_s: float = 120.0,
    skip_opening_s: float = 0.0,
) -> dict[str, float]:
    """Speech duration of each speaker inside [skip_opening_s, early_s]."""
    out: dict[str, float] = {}
    lo = max(0.0, float(skip_opening_s))
    for seg in segments:
        if seg.end_s <= lo or seg.start_s >= early_s:
            continue
        a = max(seg.start_s, lo)
        b = min(seg.end_s, early_s)
        if b > a:
            out[seg.speaker_id] = out.get(seg.speaker_id, 0.0) + (b - a)
    # ensure all speakers present
    for spk in speaker_totals(segments):
        out.setdefault(spk, 0.0)
    return out


def continuity_score(segments: list[SpeakerSegment]) -> dict[str, float]:
    """Longest uninterrupted speech span per speaker (normalized later)."""
    out: dict[str, float] = {}
    for seg in segments:
        d = seg.duration_s
        if d > out.get(seg.speaker_id, 0.0):
            out[seg.speaker_id] = d
    for spk in speaker_totals(segments):
        out.setdefault(spk, 0.0)
    return out


def _bumper_skip_s(words: list[Word] | None, *, default_s: float = 30.0) -> float:
    """If opening transcript looks like a license/bumper, skip it for early floor."""
    if not words:
        return 0.0
    head = " ".join(w.text for w in words if w.start_s <= default_s)
    if _BUMPER_LEXICON.search(head):
        return default_s
    return 0.0


def score_t1(
    segments: list[SpeakerSegment],
    *,
    early_s: float = 120.0,
    skip_opening_s: float = 0.0,
) -> dict[str, float]:
    share = talk_share(segments)
    early = _normalize(
        early_floor(segments, early_s=early_s, skip_opening_s=skip_opening_s)
    )
    cont = _normalize(continuity_score(segments))
    scores = {
        spk: (
            0.60 * share.get(spk, 0.0)
            + 0.25 * early.get(spk, 0.0)
            + 0.15 * cont.get(spk, 0.0)
        )
        for spk in share
    }
    return scores


def assign_words_midpoint(
    words: list[Word],
    segments: list[SpeakerSegment],
) -> list[tuple[Word, str]]:
    """Provisional word→speaker by midpoint (enough for T2 cues)."""
    if not segments:
        return [(w, "UNKNOWN") for w in words]
    ordered = sorted(segments, key=lambda s: s.start_s)
    attached: list[tuple[Word, str]] = []
    for w in words:
        mid = 0.5 * (w.start_s + w.end_s)
        spk = "UNKNOWN"
        for seg in ordered:
            if seg.start_s <= mid < seg.end_s or (
                mid == seg.end_s and abs(seg.end_s - mid) < 1e-6
            ):
                spk = seg.speaker_id
                break
        if spk == "UNKNOWN":
            # nearest segment
            best = None
            best_d = float("inf")
            for seg in ordered:
                if mid < seg.start_s:
                    d = seg.start_s - mid
                elif mid > seg.end_s:
                    d = mid - seg.end_s
                else:
                    d = 0.0
                if d < best_d:
                    best_d = d
                    best = seg.speaker_id
            if best is not None and best_d <= 0.55:
                spk = best
        attached.append((w, spk))
    return attached


def _collapse_turns(
    attached: list[tuple[Word, str]],
    *,
    gap_s: float = 0.6,
) -> list[tuple[str, str, float, float]]:
    """Return turns as (speaker_id, text, start_s, end_s)."""
    turns: list[tuple[str, str, float, float]] = []
    cur_spk: str | None = None
    cur_words: list[str] = []
    cur_start = 0.0
    cur_end = 0.0
    for w, spk in attached:
        if spk == "UNKNOWN":
            continue
        if cur_spk is None:
            cur_spk = spk
            cur_words = [w.text]
            cur_start, cur_end = w.start_s, w.end_s
            continue
        if spk == cur_spk and w.start_s - cur_end <= gap_s:
            cur_words.append(w.text)
            cur_end = w.end_s
        else:
            turns.append((cur_spk, " ".join(cur_words), cur_start, cur_end))
            cur_spk = spk
            cur_words = [w.text]
            cur_start, cur_end = w.start_s, w.end_s
    if cur_spk is not None and cur_words:
        turns.append((cur_spk, " ".join(cur_words), cur_start, cur_end))
    return turns


def _is_question_text(text: str) -> bool:
    """Align T2 cues with P4 question detector (Phase 10 audit follow-up)."""
    from classroom_analytics.pipeline.questions import _is_question_utterance

    # T2 scores teacher-like interrogatives; use teacher role rules.
    return _is_question_utterance(text, role="teacher")


def t2_features(
    segments: list[SpeakerSegment],
    words: list[Word] | None,
) -> dict[str, dict[str, float]]:
    """Per-speaker question_count, lexicon_hits, backchannel_ratio, talk_share."""
    speakers = list(speaker_totals(segments).keys())
    feats = {
        spk: {
            "question_count": 0.0,
            "lexicon_hits": 0.0,
            "backchannel_turns": 0.0,
            "n_turns": 0.0,
            "talk_share": 0.0,
        }
        for spk in speakers
    }
    share = talk_share(segments)
    for spk, v in share.items():
        feats.setdefault(spk, feats.get(spk, {}))
        feats[spk]["talk_share"] = v

    if not words:
        return feats

    attached = assign_words_midpoint(words, segments)
    turns = _collapse_turns(attached)
    for spk, text, _a, _b in turns:
        if spk not in feats:
            feats[spk] = {
                "question_count": 0.0,
                "lexicon_hits": 0.0,
                "backchannel_turns": 0.0,
                "n_turns": 0.0,
                "talk_share": share.get(spk, 0.0),
            }
        feats[spk]["n_turns"] += 1.0
        if _is_question_text(text):
            feats[spk]["question_count"] += 1.0
        feats[spk]["lexicon_hits"] += float(len(_TEACHER_LEXICON.findall(text)))
        if _BACKCHANNEL.match(text or ""):
            feats[spk]["backchannel_turns"] += 1.0
    return feats


def score_t2(
    segments: list[SpeakerSegment],
    words: list[Word] | None,
) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    feats = t2_features(segments, words)
    q = _normalize({s: f["question_count"] for s, f in feats.items()})
    lex = _normalize({s: f["lexicon_hits"] for s, f in feats.items()})
    share = {s: f["talk_share"] for s, f in feats.items()}
    # backchannel penalty
    scores: dict[str, float] = {}
    for spk, f in feats.items():
        n = max(f["n_turns"], 1.0)
        bc_ratio = f["backchannel_turns"] / n
        raw = 0.5 * q.get(spk, 0.0) + 0.3 * lex.get(spk, 0.0) + 0.2 * share.get(spk, 0.0)
        scores[spk] = max(0.0, raw - 0.15 * bc_ratio)
    return scores, feats


def _argmax(scores: dict[str, float]) -> str:
    if not scores:
        raise ValueError("no speakers to choose teacher from")
    # stable: highest score, then speaker_id for determinism
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def identify_teacher(
    segments: list[SpeakerSegment],
    words: list[Word] | None = None,
    *,
    rule: TeacherRule = "T1+T2",
    early_s: float = 120.0,
    tie_margin: float = 0.05,
    unassigned_max_share: float = 0.04,
) -> TeacherDecision:
    """
    Pick at most one teacher speaker.

    Tiny **opening-only / bumper-like** residuals may be ``unassigned``.
    Small non-opening residuals are labeled ``student`` (Phase 11) so interactive
    audience turns are not zeroed out of student talk-time.
    """
    if not segments:
        # Silent / empty diarization: do not crash the analyze path.
        return TeacherDecision(
            teacher_speaker_id="",
            role_map={},
            rule="empty_timeline",
            scores_t1={},
            scores_t2={},
            evidence={},
            confidence=0.0,
        )

    skip_s = _bumper_skip_s(words)
    scores1 = score_t1(segments, early_s=early_s, skip_opening_s=skip_s)
    scores2, feats = score_t2(segments, words)
    share = talk_share(segments)

    used_rule: str
    if rule == "T1":
        teacher = _argmax(scores1)
        used_rule = "T1"
    elif rule == "T2":
        teacher = _argmax(scores2) if any(scores2.values()) else _argmax(scores1)
        used_rule = "T2"
    else:
        # T1+T2: primary T1; if top-two within margin, break with T2
        ranked = sorted(scores1.items(), key=lambda kv: (-kv[1], kv[0]))
        teacher = ranked[0][0]
        used_rule = "T1"
        if len(ranked) >= 2 and (ranked[0][1] - ranked[1][1]) <= tie_margin:
            candidates = {ranked[0][0], ranked[1][0]}
            t2_best = _argmax(scores2) if scores2 else teacher
            candidates.add(t2_best)
            teacher = max(
                candidates,
                key=lambda s: (scores2.get(s, 0.0), scores1.get(s, 0.0), s),
            )
            used_rule = "T1+T2"

    # Confidence: gap between top-two T1 scores (1.0 if single speaker).
    ranked1 = sorted(scores1.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(ranked1) == 1:
        confidence = 1.0
    else:
        confidence = float(max(0.0, min(1.0, ranked1[0][1] - ranked1[1][1] + 0.5)))

    # Opening mass share per speaker (for bumper-only unassigned).
    open_mass = early_floor(segments, early_s=45.0, skip_opening_s=0.0)
    total_open = sum(open_mass.values()) or 1.0

    role_map: dict[str, str] = {}
    for spk in scores1:
        if spk == teacher:
            role_map[spk] = "teacher"
            continue
        sp_share = share.get(spk, 0.0)
        if sp_share <= unassigned_max_share:
            # Unassigned only if almost all of this speaker's mass is in opening.
            sp_open = open_mass.get(spk, 0.0)
            sp_total = sum(
                seg.duration_s for seg in segments if seg.speaker_id == spk
            ) or 1e-9
            opening_frac = sp_open / sp_total
            if opening_frac >= 0.70 or skip_s > 0 and sp_open / total_open > 0.5:
                role_map[spk] = "unassigned"
            else:
                role_map[spk] = "student"
        else:
            role_map[spk] = "student"
    for spk in scores2:
        role_map.setdefault(spk, "student" if spk != teacher else "teacher")

    if skip_s > 0:
        used_rule = f"{used_rule}+bumper_skip"

    return TeacherDecision(
        teacher_speaker_id=teacher,
        role_map=role_map,
        rule=used_rule,
        scores_t1=scores1,
        scores_t2=scores2,
        evidence=feats,
        confidence=confidence,
    )
