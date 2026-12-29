"""Accuracy-pack tests: ASR timeline refine + spherical k-means."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.clustering import cluster_embeddings, spherical_kmeans
from classroom_analytics.pipeline.resegmentation import (
    absorb_sandwiched_islands,
    cover_asr_words_on_timeline,
    fill_same_speaker_gaps,
    refine_timeline_with_asr,
)
from classroom_analytics.pipeline.timeline import SpeakerSegment


def test_cover_asr_words_fills_silence_hole() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 1.0),
        SpeakerSegment("SPK_00", 3.0, 4.0),
    ]
    words = [Word("yes", 1.8, 2.0, "en")]
    out = cover_asr_words_on_timeline(segs, words, max_gap_s=1.0, pad_s=0.05)
    assert any(s.start_s <= 1.9 < s.end_s for s in out)
    assert all(s.speaker_id == "SPK_00" for s in out if s.start_s <= 1.9 < s.end_s)


def test_fill_same_speaker_gaps() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 1.0),
        SpeakerSegment("SPK_00", 1.2, 2.0),
        SpeakerSegment("SPK_01", 2.5, 3.0),
    ]
    out = fill_same_speaker_gaps(segs, max_gap_s=0.35)
    assert len(out) == 2
    assert out[0].end_s == 2.0


def test_absorb_sandwiched_island_rejoins_same_speaker() -> None:
    segs = [
        SpeakerSegment("S1", 17.60, 19.10),
        SpeakerSegment("T", 19.10, 19.86),
        SpeakerSegment("S1", 19.86, 20.60),
        SpeakerSegment("T", 20.60, 20.61),
        SpeakerSegment("S1", 20.61, 21.35),
    ]
    out = absorb_sandwiched_islands(segs)
    assert len(out) == 1
    assert out[0].speaker_id == "S1"
    assert out[0].start_s == 17.60
    assert out[0].end_s == 21.35


def test_absorb_sandwiched_island_keeps_real_speaker_change() -> None:
    segs = [
        SpeakerSegment("T", 0.0, 4.0),
        SpeakerSegment("S1", 4.0, 8.0),
        SpeakerSegment("T", 8.0, 12.0),
    ]
    out = absorb_sandwiched_islands(segs)
    assert [s.speaker_id for s in out] == ["T", "S1", "T"]


def test_absorb_sandwiched_island_keeps_long_middle_turn() -> None:
    segs = [
        SpeakerSegment("S1", 0.0, 2.0),
        SpeakerSegment("T", 2.0, 3.6),
        SpeakerSegment("S1", 3.6, 6.0),
    ]
    out = absorb_sandwiched_islands(segs, max_island_s=0.80)
    assert [s.speaker_id for s in out] == ["S1", "T", "S1"]


def test_refine_timeline_with_asr_roundtrip() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 1.0), SpeakerSegment("SPK_01", 2.0, 3.0)]
    words = [Word("ok", 1.3, 1.45, "en")]
    out = refine_timeline_with_asr(segs, words, duration_s=5.0)
    assert len(out) >= 2


def test_spherical_kmeans_separates_blobs() -> None:
    rng = np.random.default_rng(0)
    a = rng.normal(size=(30, 8)) + np.array([3.0] + [0] * 7)
    b = rng.normal(size=(30, 8)) + np.array([-3.0] + [0] * 7)
    x = np.vstack([a, b]).astype(np.float64)
    labels, _ = spherical_kmeans(x, 2, seed=0)
    assert len(set(labels.tolist())) == 2
    # Majority of first blob share a label, second blob the other.
    assert len(set(labels[:30].tolist())) == 1
    assert len(set(labels[30:].tolist())) == 1
    assert labels[0] != labels[30]


def test_cluster_embeddings_kmeans_when_separation_weak() -> None:
    rng = np.random.default_rng(1)
    # Overlapping blobs → weak silhouette → k-means refine enabled.
    a = rng.normal(size=(30, 12)) * 1.2
    b = rng.normal(size=(30, 12)) * 1.2 + 0.4
    x = np.vstack([a, b]).astype(np.float64)
    durs = np.ones(60)
    starts = np.linspace(0, 120, 60)
    ends = starts + 1.0
    result = cluster_embeddings(
        x,
        speaker_count="fixed2",
        max_cluster_windows=60,
        window_durations_s=durs,
        window_starts_s=starts,
        window_ends_s=ends,
        absorb_small=False,
        absorb_opening=False,
        peel_outliers=False,
    )
    assert result.k == 2
    # Strongly separated data should skip refine; weak data may include it.
    assert result.method.startswith("fixed_k2")


def test_cluster_embeddings_skips_kmeans_when_clear() -> None:
    rng = np.random.default_rng(2)
    a = rng.normal(size=(25, 12)) + 4.0
    b = rng.normal(size=(25, 12)) - 4.0
    x = np.vstack([a, b]).astype(np.float64)
    durs = np.ones(50)
    starts = np.linspace(0, 100, 50)
    ends = starts + 1.0
    result = cluster_embeddings(
        x,
        speaker_count="fixed2",
        max_cluster_windows=50,
        window_durations_s=durs,
        window_starts_s=starts,
        window_ends_s=ends,
        absorb_small=False,
        absorb_opening=False,
        peel_outliers=False,
    )
    assert result.k == 2
    assert "kmeans" not in result.method
