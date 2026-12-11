"""Phase 11 speech recovery + outlier peel + role policy tests."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.clustering import (
    cluster_embeddings,
    l2_normalize,
    peel_low_cosine_islands,
)
from classroom_analytics.pipeline.speech_recovery import (
    augment_vad_with_asr_words,
    recover_quiet_gaps,
)
from classroom_analytics.pipeline.teacher import identify_teacher
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.vad import VadSegment


def test_asr_words_augment_silence_gaps() -> None:
    vad = [VadSegment(0.0, 1.0), VadSegment(5.0, 6.0)]
    words = [
        Word("hello", 0.2, 0.4, "en"),  # inside
        Word("audience", 2.0, 2.3, "en"),  # gap
        Word("answer", 2.3, 2.6, "en"),
    ]
    out = augment_vad_with_asr_words(vad, words, pad_s=0.15, gap_merge_s=0.5)
    assert any(s.start_s <= 2.0 < s.end_s for s in out)
    assert len(out) >= 2


def test_quiet_gap_recovers_relative_energy() -> None:
    sr = 16000
    # 3s silence, 1s quiet speech (rms~0.01), 1s silence, 2s loud speech
    quiet = (np.random.default_rng(0).normal(size=sr) * 0.01).astype(np.float32)
    loud = (np.random.default_rng(1).normal(size=2 * sr) * 0.08).astype(np.float32)
    # [0-3) sil, [3-4) quiet, [4-5) sil, [5-7) loud
    wav = np.concatenate(
        [
            np.zeros(3 * sr, dtype=np.float32),
            quiet,
            np.zeros(sr, dtype=np.float32),
            loud,
        ]
    )
    vad = [VadSegment(5.0, 7.0)]  # only loud known
    out = recover_quiet_gaps(
        wav,
        sr,
        vad,
        min_gap_s=0.5,
        max_gap_s=8.0,
        min_island_s=0.4,
        abs_rms_floor=0.002,
        rms_ratio=0.08,
    )
    assert any(s.start_s < 4.0 and s.end_s > 3.0 for s in out)


def test_peel_creates_student_island_not_on_cohesive() -> None:
    dim = 16
    rng = np.random.default_rng(0)
    teacher = l2_normalize(rng.normal(size=(40, dim)) * 0.03 + np.array([1.0] + [0] * (dim - 1)))
    student = l2_normalize(rng.normal(size=(8, dim)) * 0.03 + np.array([-1.0] + [0] * (dim - 1)))
    x = np.vstack([teacher, student])
    labels = np.zeros(48, dtype=np.int64)  # all dominant initially
    starts = np.concatenate([np.linspace(50, 200, 40), np.linspace(210, 220, 8)])
    ends = starts + 1.2
    out = peel_low_cosine_islands(
        x, labels, starts, ends, max_cosine=0.4, min_island_s=4.0, gap_merge_s=1.5
    )
    assert len(set(out.tolist())) == 2

    # Cohesive mono: no peel
    mono = l2_normalize(rng.normal(size=(40, dim)) * 0.02 + np.array([1.0] + [0] * (dim - 1)))
    lab = np.zeros(40, dtype=np.int64)
    st = np.linspace(50, 200, 40)
    en = st + 1.5
    out2 = peel_low_cosine_islands(mono, lab, st, en, max_cosine=0.32, min_island_s=4.0)
    assert len(set(out2.tolist())) == 1


def test_silhouette_gate_blocks_peel_when_k_clear() -> None:
    from classroom_analytics.pipeline.clustering import _silhouette_supports_extra_speaker

    assert _silhouette_supports_extra_speaker({2: 0.40, 3: 0.20}, 2) is False
    assert _silhouette_supports_extra_speaker({2: 0.365, 3: 0.342}, 2) is True


def test_peel_skipped_when_substantial_second_cluster() -> None:
    """C-like: two solid blobs must not gain a peel-created third speaker."""
    dim = 16
    rng = np.random.default_rng(3)
    a = l2_normalize(rng.normal(size=(40, dim)) * 0.04 + np.array([1.0] + [0] * (dim - 1)))
    b = l2_normalize(rng.normal(size=(18, dim)) * 0.04 + np.array([-1.0] + [0] * (dim - 1)))
    x = np.vstack([a, b])
    durs = np.ones(58) * 1.5  # second cluster mass = 27s >> 12s peel gate
    starts = np.linspace(50, 400, 58)
    ends = starts + 1.5
    r = cluster_embeddings(
        x,
        speaker_count="auto",
        window_durations_s=durs,
        window_starts_s=starts,
        window_ends_s=ends,
    )
    assert r.k == 2
    assert "+peel" not in r.method


def test_auto_cluster_two_blobs_still_k2() -> None:
    dim = 16
    rng = np.random.default_rng(1)
    a = l2_normalize(rng.normal(size=(25, dim)) * 0.04 + np.array([1.0] + [0] * (dim - 1)))
    b = l2_normalize(rng.normal(size=(25, dim)) * 0.04 + np.array([-1.0] + [0] * (dim - 1)))
    x = np.vstack([a, b])
    durs = np.ones(50) * 1.5
    starts = np.linspace(0, 200, 50)
    ends = starts + 1.5
    r = cluster_embeddings(
        x,
        speaker_count="auto",
        window_durations_s=durs,
        window_starts_s=starts,
        window_ends_s=ends,
    )
    assert r.k == 2


def test_small_non_opening_residual_is_student() -> None:
    segs = [
        SpeakerSegment("SPK_00", 100.0, 108.0),  # mid-lecture residual
        SpeakerSegment("SPK_01", 10.0, 200.0),
    ]
    d = identify_teacher(segs, None, rule="T1", unassigned_max_share=0.05)
    assert d.teacher_speaker_id == "SPK_01"
    assert d.role_map["SPK_00"] == "student"


def test_opening_tiny_residual_may_unassign() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 2.0),
        SpeakerSegment("SPK_01", 50.0, 200.0),
    ]
    d = identify_teacher(segs, None, rule="T1", unassigned_max_share=0.05)
    assert d.teacher_speaker_id == "SPK_01"
    assert d.role_map["SPK_00"] == "unassigned"
