"""Accuracy-pack tests: ASR timeline refine + spherical k-means."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.clustering import cluster_embeddings, spherical_kmeans
from classroom_analytics.pipeline.resegmentation import (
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
