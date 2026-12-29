"""Regression tests for P1–P4 audit fixes (silhouette provenance, ASR cache)."""

from __future__ import annotations

import numpy as np

from classroom_analytics.pipeline.asr import resolve_asr_chunking, reset_asr_cache
from classroom_analytics.pipeline.clustering import cluster_embeddings


def test_resolve_asr_chunking_auto_long_uses_batches() -> None:
    info = resolve_asr_chunking(270.0)
    assert info["path"] == "batched_chunks"
    assert (info["chunk_s"], info["overlap_s"]) == (28.0, 4.0)
    assert info["batch_size"] == 2


def test_resolve_asr_chunking_auto_short_is_single_pass() -> None:
    info = resolve_asr_chunking(45.0)
    assert info["path"] == "single_pass"


def test_resolve_asr_chunking_force_single() -> None:
    info = resolve_asr_chunking(270.0, chunk_s=0.0)
    assert info["path"] == "single_pass"


def test_reset_asr_cache_is_idempotent() -> None:
    reset_asr_cache()
    reset_asr_cache()


def test_cluster_silhouette_uses_aligned_subsample() -> None:
    rng = np.random.default_rng(0)
    a = rng.normal(size=(40, 16))
    b = rng.normal(size=(40, 16)) + 3.0
    x = np.vstack([a, b]).astype(np.float64)
    result = cluster_embeddings(
        x,
        speaker_count="fixed2",
        max_cluster_windows=50,
    )
    assert result.k == 2
    assert result.silhouette is not None
    # Separated blobs should score clearly above the previous misaligned ~0 bug.
    assert result.silhouette > 0.2
