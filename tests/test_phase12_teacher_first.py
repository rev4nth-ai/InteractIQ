"""Teacher-first: independent talk-time + adaptive seeding."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.teacher_first import (
    adaptive_teacher_threshold,
    run_teacher_first,
    union_interval_duration,
)
from classroom_analytics.pipeline.windows import SpeechWindow


def test_union_interval_duration_overlap() -> None:
    assert union_interval_duration([(0.0, 1.5), (0.75, 2.25)]) == 2.25


def test_peel_teacher_outliers_moves_low_sim() -> None:
    from classroom_analytics.pipeline.teacher_first import peel_teacher_outliers

    codes = np.ones(20, dtype=np.int64)
    sims = np.concatenate([np.full(17, 0.9), np.array([0.2, 0.15, 0.1])])
    durs = np.ones(20, dtype=np.float64)
    out, n = peel_teacher_outliers(
        codes, sims, durations=durs, max_peel_frac=0.2, mad_k=2.0, max_student_share=0.25
    )
    assert n >= 1
    assert int((out == 0).sum()) == n
    assert int((out == 1).sum()) == 20 - n
    assert float(durs[out != 1].sum() / durs.sum()) <= 0.25 + 1e-9


def test_adaptive_threshold_targets_share() -> None:
    rng = np.random.default_rng(0)
    # Two modes: high-sim teacher mass, low-sim students
    sims = np.concatenate([rng.normal(0.7, 0.05, 80), rng.normal(0.2, 0.05, 20)])
    durs = np.ones_like(sims)
    thr = adaptive_teacher_threshold(sims, durs, target_share=0.7, floor=0.05, ceiling=0.95)
    share = float(durs[sims >= thr].sum() / durs.sum())
    assert 0.55 <= share <= 0.85


def test_teacher_talk_independent_of_student_k() -> None:
    """Same teacher windows → same teacher_talk_s for auto vs fixed student K."""
    rng = np.random.default_rng(1)
    # Teacher cluster around e0, students around e1/e2
    e0 = np.zeros(192)
    e0[0] = 1.0
    e1 = np.zeros(192)
    e1[1] = 1.0
    e2 = np.zeros(192)
    e2[2] = 1.0
    emb = []
    windows = []
    t = 0.0
    for _ in range(40):
        emb.append(e0 + rng.normal(0, 0.01, 192))
        windows.append(SpeechWindow(id=len(windows), start_s=t, end_s=t + 1.5))
        t += 0.75
    for _ in range(10):
        emb.append(e1 + rng.normal(0, 0.01, 192))
        windows.append(SpeechWindow(id=len(windows), start_s=t, end_s=t + 1.5))
        t += 0.75
    for _ in range(8):
        emb.append(e2 + rng.normal(0, 0.01, 192))
        windows.append(SpeechWindow(id=len(windows), start_s=t, end_s=t + 1.5))
        t += 0.75
    X = np.stack(emb)
    # L2 normalize rows
    X = X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-12)
    a = run_teacher_first(X, windows, duration_s=t + 1.0, speaker_count="auto")
    b = run_teacher_first(X, windows, duration_s=t + 1.0, speaker_count="fixed2")
    assert a.teacher_talk_s == b.teacher_talk_s
    assert a.teacher_talk_s > 20.0
    # Student K may differ; teacher talk must not.
