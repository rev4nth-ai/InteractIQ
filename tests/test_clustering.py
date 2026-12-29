"""Own clustering unit tests (no SpeechBrain / sklearn)."""

import numpy as np

from classroom_analytics.pipeline.clustering import (
    cluster_embeddings,
    labels_from_history,
    l2_normalize,
    silhouette_scores,
)
from classroom_analytics.pipeline.clustering import _average_linkage_merge_history
from classroom_analytics.pipeline.timeline import build_timeline
from classroom_analytics.pipeline.windows import SpeechWindow, make_windows
from classroom_analytics.pipeline.vad import VadSegment


def _two_blobs(n_each: int = 20, dim: int = 16, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    a = l2_normalize(rng.normal(size=(n_each, dim)) * 0.05 + np.array([1.0] + [0.0] * (dim - 1)))
    b = l2_normalize(rng.normal(size=(n_each, dim)) * 0.05 + np.array([-1.0] + [0.0] * (dim - 1)))
    return np.vstack([a, b])


def test_fixed2_separates_blobs() -> None:
    x = _two_blobs()
    result = cluster_embeddings(x, speaker_count="fixed2", max_cluster_windows=100)
    assert result.k == 2
    # Most of first half one label, second half the other
    lab = result.labels
    assert len(set(lab[:20].tolist())) == 1
    assert len(set(lab[20:].tolist())) == 1
    assert lab[0] != lab[20]


def test_auto_finds_two() -> None:
    x = _two_blobs()
    result = cluster_embeddings(x, speaker_count="auto", max_cluster_windows=100)
    assert result.k == 2
    assert result.method.startswith("agglomerative_silhouette")


def test_auto_does_not_collapse_three_separated_speakers() -> None:
    rng = np.random.default_rng(7)
    dim = 16
    centers = [
        np.array([1.0] + [0.0] * (dim - 1)),
        np.array([-1.0] + [0.0] * (dim - 1)),
        np.array([0.0, 1.0] + [0.0] * (dim - 2)),
    ]
    blobs = [
        l2_normalize(rng.normal(size=(n, dim)) * 0.03 + center)
        for center, n in zip(centers, (36, 24, 24))
    ]
    x = np.vstack(blobs)
    durs = np.ones(x.shape[0]) * 1.5
    starts = np.linspace(0, 180, x.shape[0])
    ends = starts + 1.5
    result = cluster_embeddings(
        x,
        speaker_count="auto",
        window_durations_s=durs,
        window_starts_s=starts,
        window_ends_s=ends,
        max_cluster_windows=120,
    )
    assert result.k >= 3


def test_oracle_k() -> None:
    x = _two_blobs()
    result = cluster_embeddings(x, speaker_count="oracle", oracle_k=2)
    assert result.k == 2


def test_silhouette_higher_for_true_labels() -> None:
    x = _two_blobs()
    true = np.array([0] * 20 + [1] * 20)
    bad = np.array([i % 2 for i in range(40)])
    assert silhouette_scores(x, true) > silhouette_scores(x, bad)


def test_labels_from_history_k_equals_n() -> None:
    sim = np.eye(3)
    hist = _average_linkage_merge_history(sim)
    labels = labels_from_history(3, hist, 3)
    assert set(labels.tolist()) == {0, 1, 2}


def test_make_windows_and_timeline() -> None:
    vad = [VadSegment(0.0, 3.0), VadSegment(4.0, 5.5)]
    wins = make_windows(vad, window_s=1.5, hop_s=0.75, min_window_s=0.5)
    assert len(wins) >= 3
    labels = np.zeros(len(wins), dtype=np.int64)
    labels[len(wins) // 2 :] = 1
    segs = build_timeline(wins, labels, duration_s=6.0)
    assert segs
    assert all(s.end_s > s.start_s for s in segs)
