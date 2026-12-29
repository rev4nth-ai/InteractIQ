"""
Evaluate teacher identification against hand labels.

Map predicted SPK_* timelines to GT labels (T, S1, …) by maximum-overlap
Hungarian matching, then check whether the predicted teacher maps to GT ``T``.
Also report teacher talk-time absolute error under the chosen role map.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from classroom_analytics.labels_io import GtTurn
from classroom_analytics.pipeline.teacher import identify_teacher
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.timeline import SpeakerSegment


@dataclass(frozen=True)
class TeacherEvalResult:
    rule: str
    teacher_correct: bool
    predicted_teacher: str
    gt_teacher_mapped_spk: str | None
    mapping: dict[str, str]  # pred SPK -> GT label
    teacher_talk_pred_s: float
    teacher_talk_gt_s: float
    teacher_talk_abs_error_s: float


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _speech_turns(turns: list[GtTurn], *, start_s: float, end_s: float) -> list[GtTurn]:
    out: list[GtTurn] = []
    for t in turns:
        if t.label.lower() == "silence":
            continue
        a = max(t.start_s, start_s)
        b = min(t.end_s, end_s)
        if b > a:
            out.append(GtTurn(start_s=a, end_s=b, label=t.label))
    return out


def overlap_matrix(
    pred_segments: list[SpeakerSegment],
    gt_turns: list[GtTurn],
    *,
    start_s: float,
    end_s: float,
) -> tuple[list[str], list[str], np.ndarray]:
    """Return (pred_ids, gt_labels, overlap[pred, gt])."""
    preds = sorted({s.speaker_id for s in pred_segments})
    gts = _speech_turns(gt_turns, start_s=start_s, end_s=end_s)
    gt_labels = sorted({t.label for t in gts})
    mat = np.zeros((len(preds), len(gt_labels)), dtype=np.float64)
    for i, spk in enumerate(preds):
        p_segs = [s for s in pred_segments if s.speaker_id == spk]
        for j, lab in enumerate(gt_labels):
            g_segs = [t for t in gts if t.label == lab]
            ov = 0.0
            for ps in p_segs:
                pa, pb = max(ps.start_s, start_s), min(ps.end_s, end_s)
                if pb <= pa:
                    continue
                for gs in g_segs:
                    ov += _overlap(pa, pb, gs.start_s, gs.end_s)
            mat[i, j] = ov
    return preds, gt_labels, mat


def hungarian_max_overlap(mat: np.ndarray) -> list[tuple[int, int]]:
    """
    Maximum-weight assignment (pred row → gt col).

    Uses SciPy if available; otherwise brute-force for small matrices
    (classroom K is tiny).
    """
    n_r, n_c = mat.shape
    if n_r == 0 or n_c == 0:
        return []
    try:
        from scipy.optimize import linear_sum_assignment

        # maximize overlap ≡ minimize negative overlap
        cost = -mat
        # pad to square
        n = max(n_r, n_c)
        square = np.zeros((n, n), dtype=np.float64)
        square[:n_r, :n_c] = cost
        r_ind, c_ind = linear_sum_assignment(square)
        pairs = []
        for r, c in zip(r_ind.tolist(), c_ind.tolist(), strict=True):
            if r < n_r and c < n_c:
                pairs.append((r, c))
        return pairs
    except Exception:
        # Brute force permutations of min(n_r, n_c) — only for tiny K
        import itertools

        pairs_best: list[tuple[int, int]] = []
        best = -1.0
        rows = list(range(n_r))
        cols = list(range(n_c))
        k = min(n_r, n_c)
        for row_set in itertools.combinations(rows, k):
            for col_perm in itertools.permutations(cols, k):
                score = sum(mat[r, c] for r, c in zip(row_set, col_perm, strict=True))
                if score > best:
                    best = score
                    pairs_best = list(zip(row_set, col_perm, strict=True))
        return pairs_best


def map_pred_to_gt(
    pred_segments: list[SpeakerSegment],
    gt_turns: list[GtTurn],
    *,
    start_s: float,
    end_s: float,
) -> dict[str, str]:
    preds, gt_labels, mat = overlap_matrix(
        pred_segments, gt_turns, start_s=start_s, end_s=end_s
    )
    pairs = hungarian_max_overlap(mat)
    mapping: dict[str, str] = {}
    for r, c in pairs:
        if mat[r, c] > 0:  # a voice that never overlaps anybody matches nobody
            mapping[preds[r]] = gt_labels[c]
    return mapping


def gt_teacher_talk_s(gt_turns: list[GtTurn], *, start_s: float, end_s: float) -> float:
    total = 0.0
    for t in gt_turns:
        if t.label != "T":
            continue
        a = max(t.start_s, start_s)
        b = min(t.end_s, end_s)
        if b > a:
            total += b - a
    return total


def evaluate_teacher_rule(
    segments: list[SpeakerSegment],
    gt_turns: list[GtTurn],
    *,
    start_s: float,
    end_s: float,
    words: list[Word] | None = None,
    rule: str = "T1+T2",
) -> TeacherEvalResult:
    decision = identify_teacher(segments, words, rule=rule)  # type: ignore[arg-type]
    mapping = map_pred_to_gt(segments, gt_turns, start_s=start_s, end_s=end_s)

    # Which predicted SPK best overlaps GT teacher T?
    gt_teacher_spk = None
    for spk, lab in mapping.items():
        if lab == "T":
            gt_teacher_spk = spk
            break

    correct = gt_teacher_spk is not None and decision.teacher_speaker_id == gt_teacher_spk

    # Clip pred teacher speech to labelled range
    pred_teacher_s = 0.0
    for seg in segments:
        if seg.speaker_id != decision.teacher_speaker_id:
            continue
        a = max(seg.start_s, start_s)
        b = min(seg.end_s, end_s)
        if b > a:
            pred_teacher_s += b - a

    gt_s = gt_teacher_talk_s(gt_turns, start_s=start_s, end_s=end_s)
    return TeacherEvalResult(
        rule=rule,  # requested rule (ablation A2 row label)
        teacher_correct=correct,
        predicted_teacher=decision.teacher_speaker_id,
        gt_teacher_mapped_spk=gt_teacher_spk,
        mapping=mapping,
        teacher_talk_pred_s=pred_teacher_s,
        teacher_talk_gt_s=gt_s,
        teacher_talk_abs_error_s=abs(pred_teacher_s - gt_s),
    )


def ablation_a2_table(
    segments: list[SpeakerSegment],
    gt_turns: list[GtTurn],
    *,
    start_s: float,
    end_s: float,
    words: list[Word] | None = None,
) -> list[TeacherEvalResult]:
    """Run T1, T2, T1+T2 for ablation A2."""
    return [
        evaluate_teacher_rule(
            segments, gt_turns, start_s=start_s, end_s=end_s, words=words, rule=r
        )
        for r in ("T1", "T2", "T1+T2")
    ]
