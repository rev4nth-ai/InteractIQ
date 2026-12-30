"""Check voice groups by whole turns instead of single 1.5 s windows.

Two mistakes only show at this level:

1. Several people in one group. In a 72-minute class one "student" of 611 s was about nine
   people. Every window fitted the group's average, but its turns did not sound alike.
2. A group that is nobody. Short sounds, such as the teacher's own "um", differ from normal
   speech and collected in a group of their own. In that class it became a student with
   134 turns, to whom 19 of 40 replies were credited.

Our own code on ECAPA voice prints. All limits were chosen on eight public classes; see
docs/DIGITAL_ID_IMPROVEMENT_REPORT.md for the measurements.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from classroom_analytics.pipeline.clustering import _average_linkage_merge_history, l2_normalize, labels_from_history

HOP_REACH_S = 0.8
LONG_RUN = 5  # windows, about 4.5 s
# Two turns of one person are more alike than this. The teacher's own turns, joined with this
# limit, stayed one voice in all eight classes. From 0.40 on, some teachers fell apart.
SAME_PERSON = 0.35
MIN_WINDOWS = 8
MIN_RUN = 3
LOOSE_FIT = 0.45
LOOSE_TURNS = 0.22

SCRAP_TURNS = 0.20
SCRAP_LONG_SHARE = 0.20
SCRAP_MIN_RUNS = 4

# A scrap joins a known voice when it fits, and fits clearly better than any other. A voice
# that speaks right before or after gets a small bonus: context supports, it never decides.
FITS = 0.30
LEAD = 0.10
NEIGHBOUR = 0.07
TEACHER_FITS = 0.25
NOT_THE_TEACHER = 0.15

# A single window that fits teacher and students equally well was right in 21 of 48 cases.
TOSS_UP = 0.10
SANDWICH_FITS = 0.15

# How often the role of a turn was right, by its lead: how much closer the turn is to its own
# side (the teacher, or the best student voice) than to the other. Measured on 1,200 turns of
# eight public classes against their official transcripts. It says teacher or student is
# right, not which student, because the transcripts do not name them.
ROLE_CONFIDENCE = ((0.45, 0.99), (0.30, 0.95), (0.20, 0.88), (0.10, 0.77), (-9.0, 0.60))
CLEAR, LIKELY = 0.93, 0.85

GROUP_ID = "SX"  # students who answered shortly and could not be told apart
UNCLEAR_ID = "UNKNOWN"


def turn_runs(labels: np.ndarray, starts_s: np.ndarray) -> list[np.ndarray]:
    """Window positions of each unbroken stretch of one group."""
    if len(labels) == 0:
        return []
    breaks = (labels[1:] != labels[:-1]) | (np.diff(starts_s) > HOP_REACH_S)
    return np.split(np.arange(len(labels)), np.flatnonzero(breaks) + 1)


def _print(x: np.ndarray) -> np.ndarray:
    return l2_normalize(x.mean(axis=0, keepdims=True))[0]


def alike_across_turns(x: np.ndarray, runs: list[np.ndarray]) -> float | None:
    """Mean similarity between different turns of a group. None for a single turn."""
    if len(runs) < 2:
        return None
    prints = np.stack([_print(x[run]) for run in runs])
    return float((prints @ prints.T)[np.triu_indices(len(runs), 1)].mean())


def fit_without_itself(x: np.ndarray, members: np.ndarray) -> float:
    """How well windows fit the average of the *other* windows of their group."""
    if len(members) < 2:
        return 0.0
    total = x[members].sum(axis=0)
    others = l2_normalize(total[None, :] - x[members])
    return float(np.mean(np.sum(others * x[members], axis=1)))


def describe_voices(embeddings: np.ndarray, labels: np.ndarray, starts_s: np.ndarray) -> dict[int, dict[str, Any]]:
    """What the voice prints say about each group."""
    x, runs = l2_normalize(embeddings), turn_runs(labels, starts_s)
    names = sorted({int(v) for v in labels.tolist() if v >= 0})
    centres = {k: _print(x[labels == k]) for k in names}
    out = {}
    for k in names:
        own = [run for run in runs if labels[run[0]] == k]
        members = np.flatnonzero(labels == k)
        near = sorted(((float(centres[k] @ centres[j]), j) for j in names if j != k), reverse=True)
        out[k] = {
            "windows": len(members),
            "turns": len(own),
            "long_share": round(sum(len(run) for run in own if len(run) >= LONG_RUN) / len(members), 3),
            "fit": round(fit_without_itself(x, members), 3),
            "turns_alike": None if len(own) < 2 else round(alike_across_turns(x, own) or 0.0, 3),
            "nearest_voice": near[0][1] if near else None,
            "nearest_similarity": round(near[0][0], 3) if near else None,
        }
    return out


def split_merged_people(embeddings: np.ndarray, labels: np.ndarray, starts_s: np.ndarray) -> np.ndarray:
    """
    Take a group apart when its turns clearly belong to different people.

    Halving a mix of many people gives two mixes that look alike, so the check on halves
    misses it. Whole turns are compared here instead. Numbers of new groups follow the old.
    """
    x, out = l2_normalize(embeddings), labels.copy()
    runs = turn_runs(labels, starts_s)
    following = int(labels.max()) + 1 if len(labels) else 0
    for k, about in describe_voices(embeddings, labels, starts_s).items():
        if about["windows"] < 2 * MIN_WINDOWS or about["long_share"] < SCRAP_LONG_SHARE or about["fit"] >= LOOSE_FIT:
            continue
        if about["turns_alike"] is None or about["turns_alike"] >= LOOSE_TURNS:
            continue
        own = [run for run in runs if labels[run[0]] == k]
        clear = [run for run in own if len(run) >= MIN_RUN]
        if len(clear) < 2:
            continue
        prints = np.stack([_print(x[run]) for run in clear])
        history = _average_linkage_merge_history(prints @ prints.T)
        merges = next((i for i, step in enumerate(history) if step[2] < SAME_PERSON), len(history))
        people = labels_from_history(len(clear), history, len(clear) - merges)
        groups = [np.concatenate([clear[j] for j in np.flatnonzero(people == p)]) for p in sorted(set(people.tolist()))]
        groups = sorted((g for g in groups if len(g) >= MIN_WINDOWS), key=len, reverse=True)
        if len(groups) < 2:
            continue
        centres = np.stack([_print(x[g]) for g in groups])
        for run in own:
            best = int(np.argmax(centres @ _print(x[run])))
            out[run] = k if best == 0 else following + best - 1
        following += len(groups) - 1
    return out


@dataclass(frozen=True)
class Settled:
    """Labels after every scrap was judged. ``group`` and ``unclear`` are new label numbers."""

    labels: np.ndarray
    group: int
    unclear: int
    info: dict[str, Any] = field(default_factory=dict)
    # (first window, last window, lead) of every turn that has a voice
    leads: list[tuple[int, int, float]] = field(default_factory=list)


def leftover_groups(about: dict[int, dict[str, Any]]) -> list[int]:
    """Groups that hold only short pieces that do not sound like one person."""
    return [
        k
        for k, v in about.items()
        if v["turns"] >= SCRAP_MIN_RUNS and v["long_share"] < SCRAP_LONG_SHARE and v["turns_alike"] is not None and v["turns_alike"] < SCRAP_TURNS
    ]


def settle_leftovers(embeddings: np.ndarray, labels: np.ndarray, starts_s: np.ndarray, teacher: int) -> Settled:
    """
    Judge each piece of the leftover groups by itself.

    It joins the voice it fits. If it fits none and is far from the teacher, it stays with
    the students who could not be told apart. Otherwise the voice is unclear, and the speech
    is credited to nobody.
    """
    x = l2_normalize(embeddings)
    group = int(labels.max(initial=0)) + 1
    unclear = group + 1
    about = describe_voices(embeddings, labels, starts_s)
    scraps = [k for k in leftover_groups(about) if k != teacher]
    known = [k for k in about if k not in scraps]
    info = {"groups": len(scraps), "pieces": 0, "to_known_voice": 0, "not_told_apart": 0, "unclear": 0}
    if teacher not in known:
        return Settled(labels, group, unclear, info)
    centres = np.stack([_print(x[labels == k]) for k in known])
    out = labels.copy()
    runs = turn_runs(labels, starts_s)

    def beside(i: int, j: int) -> int | None:
        """The voice of a neighbouring turn that touches this one."""
        if not 0 <= j < len(runs):
            return None
        first, second = (runs[i], runs[j]) if i < j else (runs[j], runs[i])
        return int(labels[runs[j][0]]) if starts_s[second[0]] - starts_s[first[-1]] <= 2 * HOP_REACH_S else None

    for i, run in enumerate(runs):
        if int(labels[run[0]]) not in scraps:
            continue
        info["pieces"] += 1
        fits = centres @ _print(x[run])
        nearby = [beside(i, i - 1), beside(i, i + 1)]
        scores = fits + NEIGHBOUR * np.asarray([nearby.count(k) for k in known])
        order = np.argsort(-scores)
        best, lead = int(order[0]), float(scores[order[0]] - scores[order[1]]) if len(known) > 1 else 1.0
        to_teacher = float(fits[known.index(teacher)])
        if (scores[best] >= FITS and lead >= LEAD) or (known[best] == teacher and to_teacher >= TEACHER_FITS):
            out[run] = known[best]
            info["to_known_voice"] += 1
        elif to_teacher < NOT_THE_TEACHER:
            out[run] = group
            info["not_told_apart"] += 1
        else:
            out[run] = unclear
            info["unclear"] += 1
    leads = _settle_toss_ups(x, out, starts_s, known, centres, teacher, unclear, info)
    return Settled(out, group, unclear, info, leads)


def _settle_toss_ups(
    x: np.ndarray, labels: np.ndarray, starts_s: np.ndarray, known: list[int], centres: np.ndarray, teacher: int, unclear: int, info: dict[str, Any]
) -> list[tuple[int, int, float]]:
    """
    Give up on single windows that fit both sides equally well, and return the lead of every turn.

    When one voice speaks before and after such a window, and it fits that voice, it is that
    voice. This changes ``labels`` in place.
    """
    info.update(joined_neighbour=0, toss_ups=0)
    at_teacher = known.index(teacher)
    others = [i for i in range(len(known)) if i != at_teacher]

    def lead_of(run: np.ndarray, voice: int) -> float:
        fits = centres @ _print(x[run])
        lead = float(fits[at_teacher] - max((fits[i] for i in others), default=0.0))
        return lead if voice == teacher else -lead

    runs = turn_runs(labels, starts_s)
    changed = labels.copy()
    for i, run in enumerate(runs):
        voice = int(labels[run[0]])
        if voice < 0 or voice == unclear or len(run) > 1 or not others or lead_of(run, voice) >= TOSS_UP:
            continue
        beside = [
            int(labels[runs[j][0]])
            for j, gap in ((i - 1, starts_s[run[0]] - starts_s[runs[i - 1][-1]]), (i + 1, starts_s[runs[(i + 1) % len(runs)][0]] - starts_s[run[-1]]))
            if 0 <= j < len(runs) and 0 <= gap <= 2 * HOP_REACH_S
        ]
        if len(beside) == 2 and beside[0] == beside[1] and beside[0] in known and float(centres[known.index(beside[0])] @ x[run[0]]) >= SANDWICH_FITS:
            changed[run] = beside[0]
            info["joined_neighbour"] += 1
        else:
            changed[run] = unclear
            info["toss_ups"] += 1
    labels[:] = changed
    return [
        (int(run[0]), int(run[-1]), round(lead_of(run, int(labels[run[0]])), 3))
        for run in turn_runs(labels, starts_s)
        if 0 <= int(labels[run[0]]) != unclear
    ]


def role_confidence(lead: float) -> float:
    """The measured share of turns with such a lead whose role was right."""
    return next(share for least, share in ROLE_CONFIDENCE if lead >= least)


def certainty_of(confidence: float) -> str:
    return "clear" if confidence >= CLEAR else "likely" if confidence >= LIKELY else "weak"


def add_turn_confidence(timeline: list[dict[str, Any]], spans: list[tuple[float, float, float]]) -> None:
    """Write how sure the role of each timeline row is. ``spans`` are (start, end, lead) in time order."""
    first = 0
    for row in timeline:
        if row.get("role") not in {"teacher", "student"}:
            continue
        start, end = float(row["start_s"]), float(row["end_s"])
        while first < len(spans) and spans[first][1] <= start:
            first += 1
        weight = total = 0.0
        for a, b, lead in spans[first:]:
            if a >= end:
                break
            shared = min(b, end) - max(a, start)
            if shared > 0:
                weight, total = weight + shared, total + shared * lead
        if weight:
            row["confidence"] = role_confidence(total / weight)
            row["certainty"] = certainty_of(row["confidence"])
