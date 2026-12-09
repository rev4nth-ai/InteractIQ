"""
Own speaker clustering (no sklearn / HDBSCAN / ready-made diarization).

Algorithm
---------
1. L2-normalized ECAPA embeddings.
2. Agglomerative clustering with **average linkage** on cosine similarity
   (explicit merge loop — our code, not a library clusterer).
3. Speaker count *K* via hand-rolled silhouette on cosine distance
   ``d = 1 - cos``, capped at ``K_max`` (DESIGN §5).

For long lessons (many windows) we subsample up to ``max_cluster_windows``
to build clusters, then assign every window to the nearest centroid. That keeps
CPU time practical without calling an external clustering package.

Justification for auto-K (logged in provenance):
    Score each candidate k in [1, K_max] with mean silhouette over the (sub)set
    used for tree building. Prefer k>=2 only when it improves on the trivial
    one-speaker case.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ClusteringResult:
    labels: np.ndarray  # int64 shape (N,)
    k: int
    method: str
    silhouette: float | None
    scores_by_k: dict[int, float]
    n_clustered: int
    n_assigned: int


def l2_normalize(embeddings: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    x = np.asarray(embeddings, dtype=np.float64)
    if x.ndim != 2:
        raise ValueError("embeddings must be 2-D (N, D)")
    norms = np.linalg.norm(x, axis=1, keepdims=True)
    return x / np.maximum(norms, eps)


def _average_linkage_merge_history(sim: np.ndarray) -> list[tuple[int, int, float, int]]:
    """Return merges (cluster_a, cluster_b, similarity, new_id) in order."""
    n = sim.shape[0]
    active: set[int] = set(range(n))
    members: dict[int, list[int]] = {i: [i] for i in range(n)}
    next_id = n
    leaf_sim = sim
    history: list[tuple[int, int, float, int]] = []

    def cluster_sim(a: int, b: int) -> float:
        ma, mb = members[a], members[b]
        return float(np.mean(leaf_sim[np.ix_(ma, mb)]))

    while len(active) > 1:
        best_sim = -np.inf
        best_pair: tuple[int, int] | None = None
        alive = sorted(active)
        for i, ca in enumerate(alive):
            for cb in alive[i + 1 :]:
                s = cluster_sim(ca, cb)
                if s > best_sim:
                    best_sim = s
                    best_pair = (ca, cb)
        assert best_pair is not None
        ca, cb = best_pair
        new_id = next_id
        next_id += 1
        members[new_id] = members[ca] + members[cb]
        active.remove(ca)
        active.remove(cb)
        active.add(new_id)
        history.append((ca, cb, best_sim, new_id))
        del members[ca]
        del members[cb]
    return history


def labels_from_history(n: int, history: list[tuple[int, int, float, int]], k: int) -> np.ndarray:
    """Cut the dendrogram after ``n - k`` merges → ``k`` clusters."""
    if k < 1:
        raise ValueError("k must be >= 1")
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    if k >= n:
        return np.arange(n, dtype=np.int64)

    members: dict[int, list[int]] = {i: [i] for i in range(n)}
    for step in range(n - k):
        ca, cb, _sim, new_id = history[step]
        members[new_id] = members.pop(ca) + members.pop(cb)

    labels = np.empty(n, dtype=np.int64)
    for cluster_i, idxs in enumerate(members.values()):
        for leaf in idxs:
            labels[leaf] = cluster_i
    return labels


def silhouette_scores(embeddings: np.ndarray, labels: np.ndarray) -> float:
    """Mean silhouette with d_ij = 1 - cosine (no sklearn)."""
    x = l2_normalize(embeddings)
    n = x.shape[0]
    labels = np.asarray(labels, dtype=np.int64)
    if n < 2:
        return 0.0
    uniq = np.unique(labels)
    if uniq.size < 2:
        return 0.0

    sim = x @ x.T
    dist = 1.0 - sim
    np.fill_diagonal(dist, 0.0)

    s_vals = np.zeros(n, dtype=np.float64)
    for i in range(n):
        own = labels == labels[i]
        own_count = int(own.sum()) - 1
        if own_count <= 0:
            s_vals[i] = 0.0
            continue
        a = float(dist[i, own].sum() - dist[i, i]) / own_count
        b = np.inf
        for lab in uniq:
            if lab == labels[i]:
                continue
            mask = labels == lab
            b = min(b, float(dist[i, mask].mean()))
        denom = max(a, b)
        s_vals[i] = 0.0 if denom == 0 else (b - a) / denom
    return float(np.mean(s_vals))


def _uniform_indices(n: int, m: int, rng: np.random.Generator) -> np.ndarray:
    if m >= n:
        return np.arange(n, dtype=np.int64)
    # Evenly spaced + tiny jitter via permutation of bins
    return np.linspace(0, n - 1, num=m, dtype=np.int64)


def estimate_k_from_history(
    embeddings: np.ndarray,
    history: list[tuple[int, int, float, int]],
    *,
    k_max: int = 12,
    min_margin_over_one: float = 0.02,
) -> tuple[int, dict[int, float]]:
    x = l2_normalize(embeddings)
    n = x.shape[0]
    if n <= 1:
        return max(n, 0), ({1: 0.0} if n == 1 else {})

    k_cap = max(1, min(k_max, n))
    scores: dict[int, float] = {1: 0.0}
    for k in range(2, k_cap + 1):
        labels = labels_from_history(n, history, k)
        scores[k] = silhouette_scores(x, labels)

    best_k = 1
    best_score = 0.0
    for k, sc in scores.items():
        if k == 1:
            continue
        threshold = best_score + (min_margin_over_one if best_k == 1 else 0.0)
        if sc > threshold:
            best_k, best_score = k, sc
    if best_k >= 2 and scores.get(best_k, 0.0) <= 0.0:
        best_k = 1
    return best_k, scores


def _centroids(embeddings: np.ndarray, labels: np.ndarray, k: int) -> np.ndarray:
    x = l2_normalize(embeddings)
    d = x.shape[1]
    cents = np.zeros((k, d), dtype=np.float64)
    for lab in range(k):
        mask = labels == lab
        if not np.any(mask):
            continue
        cents[lab] = l2_normalize(x[mask].mean(axis=0, keepdims=True))[0]
    return cents


def _assign_nearest(embeddings: np.ndarray, centroids: np.ndarray) -> np.ndarray:
    x = l2_normalize(embeddings)
    c = l2_normalize(centroids)
    # cosine similarity → argmax
    sims = x @ c.T
    return np.argmax(sims, axis=1).astype(np.int64)


def cluster_embeddings(
    embeddings: np.ndarray,
    *,
    speaker_count: str = "auto",
    oracle_k: int | None = None,
    k_max: int = 12,
    max_cluster_windows: int = 300,
    seed: int = 0,
) -> ClusteringResult:
    """
    Cluster window embeddings.

    ``speaker_count``:
      - ``auto``: silhouette / dendrogram estimate (ablation A1 variant A)
      - ``fixed2``: force K=2 (ablation A1 variant B)
      - ``oracle``: use ``oracle_k`` from ground truth (eval only)
    """
    x_all = l2_normalize(embeddings)
    n = x_all.shape[0]
    if n == 0:
        return ClusteringResult(
            labels=np.zeros(0, dtype=np.int64),
            k=0,
            method=f"average_linkage/{speaker_count}",
            silhouette=None,
            scores_by_k={},
            n_clustered=0,
            n_assigned=0,
        )
    if n == 1:
        return ClusteringResult(
            labels=np.zeros(1, dtype=np.int64),
            k=1,
            method=f"average_linkage/{speaker_count}",
            silhouette=0.0,
            scores_by_k={1: 0.0},
            n_clustered=1,
            n_assigned=1,
        )

    rng = np.random.default_rng(seed)
    idx = _uniform_indices(n, max_cluster_windows, rng)
    x = x_all[idx]
    n_sub = x.shape[0]
    sim = x @ x.T
    history = _average_linkage_merge_history(sim)

    if speaker_count == "auto":
        k, scores = estimate_k_from_history(x, history, k_max=k_max)
        method = "agglomerative_silhouette"
    elif speaker_count == "fixed2":
        k = 2 if n_sub >= 2 else 1
        method = "fixed_k2"
        scores = {1: 0.0}
        for cand in range(2, min(k_max, n_sub) + 1):
            scores[cand] = silhouette_scores(x, labels_from_history(n_sub, history, cand))
    elif speaker_count == "oracle":
        if oracle_k is None or oracle_k < 1:
            raise ValueError("oracle speaker_count requires oracle_k >= 1")
        k = min(int(oracle_k), n_sub)
        method = "oracle_k"
        scores = {1: 0.0}
        for cand in range(2, min(k_max, n_sub) + 1):
            scores[cand] = silhouette_scores(x, labels_from_history(n_sub, history, cand))
    else:
        raise ValueError(f"unknown speaker_count mode: {speaker_count!r}")

    sub_labels = labels_from_history(n_sub, history, k)
    cents = _centroids(x, sub_labels, k)
    labels = _assign_nearest(x_all, cents)
    # Ensure label ids are 0..k'-1 for non-empty clusters
    used = sorted(set(labels.tolist()))
    remap = {old: i for i, old in enumerate(used)}
    labels = np.asarray([remap[int(v)] for v in labels], dtype=np.int64)
    k_eff = len(used)
    sil = silhouette_scores(x_all[: min(n, max_cluster_windows)], labels[idx]) if k_eff >= 2 else 0.0

    return ClusteringResult(
        labels=labels,
        k=k_eff,
        method=method,
        silhouette=sil,
        scores_by_k=scores,
        n_clustered=n_sub,
        n_assigned=n,
    )
