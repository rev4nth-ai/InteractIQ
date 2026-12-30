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


# Silhouette below this means the clusters are not clearly different voices.
WEAK_SEPARATION = 0.20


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
    """
    Return merges (cluster_a, cluster_b, similarity, new_id) in order.

    Phase 10: Lance–Williams average-linkage updates on an explicit cluster–cluster
    similarity table (still our code, no sklearn). Avoids recomputing mean(leaf
    block) from scratch each candidate pair — material for long classroom runs.
    """
    n = int(sim.shape[0])
    if n <= 1:
        return []

    # Dense table indexed by cluster id; unused rows left as -inf.
    max_ids = 2 * n
    table = np.full((max_ids, max_ids), -np.inf, dtype=np.float64)
    table[:n, :n] = sim
    np.fill_diagonal(table[:n, :n], -np.inf)  # never self-merge

    active: set[int] = set(range(n))
    sizes = np.ones(max_ids, dtype=np.int64)
    next_id = n
    history: list[tuple[int, int, float, int]] = []

    while len(active) > 1:
        # Deterministic order for tie-breaks; NumPy argmax on upper triangle.
        alive = sorted(active)
        m = len(alive)
        sub = table[np.ix_(alive, alive)].copy()
        # Mask diagonal + lower triangle so argmax is unique/stable.
        tril = np.tril_indices(m)
        sub[tril] = -np.inf
        flat = int(np.argmax(sub))
        i0, i1 = divmod(flat, m)
        if not np.isfinite(sub[i0, i1]):
            break
        ca, cb = alive[i0], alive[i1]
        if ca > cb:
            ca, cb = cb, ca
        best_sim = float(sub[i0, i1])
        new_id = next_id
        next_id += 1
        na, nb = int(sizes[ca]), int(sizes[cb])
        sizes[new_id] = na + nb
        # Vectorized UPGMA update vs remaining clusters.
        others = np.asarray([ck for ck in alive if ck != ca and ck != cb], dtype=np.int64)
        if others.size:
            s_new = (na * table[ca, others] + nb * table[cb, others]) / float(na + nb)
            table[new_id, others] = s_new
            table[others, new_id] = s_new
        table[new_id, new_id] = -np.inf
        active.remove(ca)
        active.remove(cb)
        active.add(new_id)
        history.append((ca, cb, best_sim, new_id))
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
    """Mean silhouette with d_ij = 1 - cosine (no sklearn). Vectorized clusters."""
    x = l2_normalize(embeddings)
    n = x.shape[0]
    labels = np.asarray(labels, dtype=np.int64)
    if n < 2:
        return 0.0
    uniq = np.unique(labels)
    if uniq.size < 2:
        return 0.0

    dist = 1.0 - (x @ x.T)
    np.fill_diagonal(dist, 0.0)

    # Precompute per-cluster member index lists.
    members = {int(lab): np.flatnonzero(labels == lab) for lab in uniq}
    s_vals = np.zeros(n, dtype=np.float64)
    for i in range(n):
        own_lab = int(labels[i])
        own = members[own_lab]
        own_count = own.size - 1
        if own_count <= 0:
            s_vals[i] = 0.0
            continue
        a = float(dist[i, own].sum()) / own_count  # diag already 0
        b = np.inf
        for lab, idxs in members.items():
            if lab == own_lab:
                continue
            b = min(b, float(dist[i, idxs].mean()))
        denom = max(a, b)
        s_vals[i] = 0.0 if denom == 0 else (b - a) / denom
    return float(np.mean(s_vals))


def _uniform_indices(n: int, m: int, rng: np.random.Generator | None = None) -> np.ndarray:
    """Deterministic evenly spaced subsample (rng reserved; unused for stability)."""
    del rng  # API kept for call-site compatibility; sampling is deterministic.
    if m >= n:
        return np.arange(n, dtype=np.int64)
    return np.linspace(0, n - 1, num=m, dtype=np.int64)


def estimate_k_by_sim_threshold(
    n: int,
    history: list[tuple[int, int, float, int]],
    *,
    min_merge_sim: float = 0.18,
    k_max: int = 8,
) -> int:
    """
    Cut average-linkage dendrogram while merge cosine similarity stays high.

    Inspired by SpeechBrain AMI AHC ``distance_threshold`` (cosine), but uses
    our own merge history (no sklearn). Lower ``min_merge_sim`` → more merging
    → fewer speakers (typical classroom default).
    """
    if n <= 1:
        return max(n, 0)
    merges = 0
    for _ca, _cb, sim, _new_id in history:
        if float(sim) < float(min_merge_sim):
            break
        merges += 1
        if n - merges <= 1:
            break
    k = n - merges
    return int(max(1, min(k_max, k, n)))


def estimate_k_from_history(
    embeddings: np.ndarray,
    history: list[tuple[int, int, float, int]],
    *,
    k_max: int = 12,
    min_margin_over_one: float = 0.02,
    min_merge_sim: float = 0.18,
    prefer_threshold: bool = True,
) -> tuple[int, dict[int, float]]:
    x = l2_normalize(embeddings)
    n = x.shape[0]
    if n <= 1:
        return max(n, 0), ({1: 0.0} if n == 1 else {})

    # Cap K by evidence: short clips with few windows must not explode to K_max.
    # Rule of thumb: at least ~6 windows per speaker on average.
    k_cap = max(1, min(k_max, n, max(2, n // 6)))
    scores: dict[int, float] = {1: 0.0}
    for k in range(2, k_cap + 1):
        labels = labels_from_history(n, history, k)
        scores[k] = silhouette_scores(x, labels)

    # Prefer fewer speakers: score = silhouette - complexity penalty.
    # Stops auto-K from picking huge K when silhouette edges up slightly.
    best_k = 1
    best_adj = -1.0
    for k, sc in scores.items():
        adj = sc - 0.05 * max(0, k - 1)  # Phase 8: stronger complexity penalty
        if k == 1:
            adj = 0.0
        if k >= 2 and sc < min_margin_over_one:
            continue
        if adj > best_adj:
            best_k, best_adj = k, adj
    if best_k >= 2 and scores.get(best_k, 0.0) <= 0.0:
        best_k = 1

    # Phase 8 hybrid: similarity-threshold cut (AMI-style) vs silhouette.
    if prefer_threshold:
        k_thr = estimate_k_by_sim_threshold(
            n, history, min_merge_sim=min_merge_sim, k_max=k_cap
        )
        # Prefer the more conservative (smaller) K when silhouette is weak.
        sil_best = scores.get(best_k, 0.0)
        if k_thr < best_k and sil_best < 0.12:
            best_k = k_thr
        elif abs(k_thr - best_k) >= 2 and scores.get(k_thr, -1.0) >= sil_best - 0.02:
            best_k = min(best_k, k_thr)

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


def spherical_kmeans(
    embeddings: np.ndarray,
    k: int,
    *,
    init_centroids: np.ndarray | None = None,
    max_iter: int = 25,
    seed: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Cosine / spherical k-means (own code).

    JEDM classroom diarization (2025) found k-means on ECAPA embeddings beat
    agglomerative clustering for talk-time estimation when K is known. We use
    AHC only to propose K + init, then refine with this step.
    """
    x = l2_normalize(embeddings)
    n = x.shape[0]
    if n == 0 or k <= 0:
        return np.zeros(0, dtype=np.int64), np.zeros((0, x.shape[1] if x.ndim == 2 else 0))
    k_eff = max(1, min(int(k), n))
    rng = np.random.default_rng(seed)
    if init_centroids is not None and init_centroids.shape[0] >= k_eff:
        cents = l2_normalize(init_centroids[:k_eff].astype(np.float64))
    else:
        # Farthest-point init on the unit sphere (no sklearn).
        first = int(rng.integers(0, n))
        chosen = [first]
        min_sim = x @ x[first]
        for _ in range(1, k_eff):
            nxt = int(np.argmin(min_sim))
            chosen.append(nxt)
            min_sim = np.minimum(min_sim, x @ x[nxt])
        cents = x[np.asarray(chosen, dtype=np.int64)]

    labels = np.zeros(n, dtype=np.int64)
    for _ in range(max_iter):
        sims = x @ cents.T
        new_labels = np.argmax(sims, axis=1).astype(np.int64)
        new_cents = np.zeros_like(cents)
        empty = False
        for lab in range(k_eff):
            mask = new_labels == lab
            if not np.any(mask):
                empty = True
                new_cents[lab] = cents[lab]
                continue
            new_cents[lab] = l2_normalize(x[mask].mean(axis=0, keepdims=True))[0]
        if empty:
            # Re-seed empty clusters to farthest residual points.
            for lab in range(k_eff):
                if np.any(new_labels == lab):
                    continue
                sims_all = x @ new_cents.T
                residual = np.max(sims_all, axis=1)
                nxt = int(np.argmin(residual))
                new_cents[lab] = x[nxt]
                new_labels[nxt] = lab
        if np.array_equal(new_labels, labels):
            labels = new_labels
            cents = new_cents
            break
        labels = new_labels
        cents = new_cents
    return labels, cents


def absorb_small_clusters(
    embeddings: np.ndarray,
    labels: np.ndarray,
    *,
    durations_s: np.ndarray | None = None,
    min_cluster_speech_s: float = 12.0,
    min_cluster_fraction: float = 0.05,
    min_cluster_windows: int = 4,
    absorb_min_cosine: float = 0.55,
    noise_max_speech_s: float = 4.0,
) -> np.ndarray:
    """
    Reassign tiny / transient clusters to the nearest large-cluster centroid
    **only when** they look like fragments of that speaker (high cosine) or
    pure noise (very short). Distinct short student clusters are preserved.

    Adapted from AHC min-cluster-size post-processing — own code, no pyannote.
    """
    x = l2_normalize(embeddings)
    labels = np.asarray(labels, dtype=np.int64).copy()
    n = labels.shape[0]
    if n == 0:
        return labels

    if durations_s is None:
        durations_s = np.ones(n, dtype=np.float64)
    else:
        durations_s = np.asarray(durations_s, dtype=np.float64)
        if durations_s.shape[0] != n:
            raise ValueError("durations_s must match embeddings length")

    uniq = sorted(set(labels.tolist()))
    if len(uniq) <= 1:
        return labels

    total_speech = float(durations_s.sum()) or 1.0
    mass: dict[int, float] = {}
    counts: dict[int, int] = {}
    for lab in uniq:
        mask = labels == lab
        mass[lab] = float(durations_s[mask].sum())
        counts[lab] = int(mask.sum())

    large: list[int] = []
    small: list[int] = []
    floor = max(min_cluster_speech_s, min_cluster_fraction * total_speech)
    for lab in uniq:
        if mass[lab] >= floor and counts[lab] >= min_cluster_windows:
            large.append(lab)
        else:
            small.append(lab)

    if not small:
        return labels
    if not large:
        # Keep the heaviest cluster as the only "large" anchor.
        anchor = max(uniq, key=lambda lab: (mass[lab], counts[lab], -lab))
        large = [anchor]
        small = [lab for lab in uniq if lab != anchor]
        if not small:
            return labels

    cents = {}
    for lab in large:
        mask = labels == lab
        cents[lab] = l2_normalize(x[mask].mean(axis=0, keepdims=True))[0]

    for lab in small:
        mask = labels == lab
        if not np.any(mask):
            continue
        emb = l2_normalize(x[mask].mean(axis=0, keepdims=True))[0]
        best = max(large, key=lambda L: float(emb @ cents[L]))
        best_sim = float(emb @ cents[best])
        members = x[mask]
        within = float(np.mean(members @ emb)) if members.shape[0] else 0.0
        # A short cluster is treated as noise only when its windows do not agree
        # with each other. A brief but coherent speaker is kept even below the
        # old duration floor, so a real short turn is not absorbed just because
        # it is short.
        incoherent = members.shape[0] < 2 or within < 0.45
        if best_sim >= absorb_min_cosine or (mass[lab] <= noise_max_speech_s and incoherent):
            labels[mask] = best

    # Compact to 0..k'-1
    used = sorted(set(labels.tolist()))
    remap = {old: i for i, old in enumerate(used)}
    return np.asarray([remap[int(v)] for v in labels], dtype=np.int64)


def absorb_opening_outlier_clusters(
    embeddings: np.ndarray,
    labels: np.ndarray,
    window_starts_s: np.ndarray,
    window_ends_s: np.ndarray,
    *,
    opening_s: float = 45.0,
    max_opening_share: float = 0.08,
    min_opening_fraction_of_cluster: float = 0.70,
) -> np.ndarray:
    """
    Absorb clusters that exist almost only in the recording opening (bumpers /
    channel intros) into the dominant later speaker.
    """
    x = l2_normalize(embeddings)
    labels = np.asarray(labels, dtype=np.int64).copy()
    starts = np.asarray(window_starts_s, dtype=np.float64)
    ends = np.asarray(window_ends_s, dtype=np.float64)
    n = labels.shape[0]
    if n == 0:
        return labels

    durs = np.maximum(0.0, ends - starts)
    total = float(durs.sum()) or 1.0
    uniq = sorted(set(labels.tolist()))
    if len(uniq) <= 1:
        return labels

    mass = {lab: float(durs[labels == lab].sum()) for lab in uniq}
    dominant = max(uniq, key=lambda lab: mass[lab])

    for lab in uniq:
        if lab == dominant:
            continue
        mask = labels == lab
        lab_mass = mass[lab]
        if lab_mass <= 0:
            continue
        # Overlap of windows with [0, opening_s]
        open_overlap = np.minimum(ends[mask], opening_s) - np.maximum(starts[mask], 0.0)
        open_overlap = np.maximum(0.0, open_overlap)
        open_mass = float(open_overlap.sum())
        if lab_mass / total > max_opening_share:
            continue
        if open_mass / lab_mass < min_opening_fraction_of_cluster:
            continue
        labels[mask] = dominant

    used = sorted(set(labels.tolist()))
    remap = {old: i for i, old in enumerate(used)}
    return np.asarray([remap[int(v)] for v in labels], dtype=np.int64)


def peel_low_cosine_islands(
    embeddings: np.ndarray,
    labels: np.ndarray,
    window_starts_s: np.ndarray,
    window_ends_s: np.ndarray,
    *,
    max_cosine: float = 0.28,
    min_island_s: float = 6.0,
    min_island_windows: int = 4,
    exclude_opening_s: float = 45.0,
    gap_merge_s: float = 1.5,
    max_peels: int = 1,
) -> np.ndarray:
    """
    Peel temporally coherent low-cosine islands off the dominant speaker.

    Protects mono lectures (A): cohesive teacher windows rarely peel.
    Helps interactive classrooms (B): short distant turns can form a student.
    Caps peels at ``max_peels`` (default 1) to avoid oversplitting (C).
    """
    x = l2_normalize(embeddings)
    labels = np.asarray(labels, dtype=np.int64).copy()
    starts = np.asarray(window_starts_s, dtype=np.float64)
    ends = np.asarray(window_ends_s, dtype=np.float64)
    n = labels.shape[0]
    if n == 0:
        return labels

    durs = np.maximum(0.0, ends - starts)
    uniq = sorted(set(labels.tolist()))
    mass = {lab: float(durs[labels == lab].sum()) for lab in uniq}
    dominant = max(uniq, key=lambda lab: mass[lab])
    mask_dom = labels == dominant
    if int(mask_dom.sum()) < 8:
        return labels

    cent = l2_normalize(x[mask_dom].mean(axis=0, keepdims=True))[0]
    sims = x @ cent

    outlier_idx = [
        i
        for i in range(n)
        if labels[i] == dominant
        and float(sims[i]) < max_cosine
        and float(starts[i]) >= exclude_opening_s
    ]
    if len(outlier_idx) < min_island_windows:
        return labels

    # Temporal islands among outliers
    outlier_idx.sort(key=lambda i: starts[i])
    islands: list[list[int]] = []
    cur = [outlier_idx[0]]
    for i in outlier_idx[1:]:
        if starts[i] - ends[cur[-1]] <= gap_merge_s:
            cur.append(i)
        else:
            islands.append(cur)
            cur = [i]
    islands.append(cur)

    # Rank qualifying islands by mass; peel only the strongest few.
    candidates: list[tuple[float, float, list[int]]] = []
    for island in islands:
        island_mass = float(sum(durs[i] for i in island))
        if len(island) < min_island_windows or island_mass < min_island_s:
            continue
        mean_sim = float(np.mean([sims[i] for i in island]))
        # Prefer large, far islands (low mean cosine to dominant).
        candidates.append((island_mass, -mean_sim, island))
    candidates.sort(reverse=True)

    new_lab = int(max(uniq) + 1)
    peeled = False
    for _mass, _neg_sim, island in candidates[: max(0, max_peels)]:
        for i in island:
            labels[i] = new_lab
        peeled = True
        new_lab += 1

    if not peeled:
        return labels

    used = sorted(set(labels.tolist()))
    remap = {old: i for i, old in enumerate(used)}
    return np.asarray([remap[int(v)] for v in labels], dtype=np.int64)


def _silhouette_supports_extra_speaker(
    scores_by_k: dict[int, float],
    current_k: int,
    *,
    max_gap: float = 0.04,
) -> bool:
    """True when K+1 is nearly as good as current K (under-clustering signal)."""
    if current_k < 1:
        return False
    sil_k = float(scores_by_k.get(current_k, 0.0))
    sil_next = float(scores_by_k.get(current_k + 1, -1.0))
    if sil_next < 0.0:
        return False
    return sil_next >= sil_k - max_gap


def refine_assigned_clusters(
    embeddings: np.ndarray,
    labels: np.ndarray,
    *,
    min_margin: float = 0.04,
    max_iter: int = 8,
) -> tuple[np.ndarray, int]:
    """
    Reassign windows to the nearest full-set centroid when the margin is clear.

    Auto clustering builds centroids from a subsample, then assigns every window.
    After that assignment the full-set centroid can move, leaving some windows
    closer to another speaker. This pass repairs those assignments. It does not
    choose K and it does not move a window on a weak margin.
    """
    x = l2_normalize(embeddings)
    labels = np.asarray(labels, dtype=np.int64).copy()
    if labels.size == 0:
        return labels, 0
    flips_total = 0
    for _ in range(max_iter):
        uniq = sorted(set(int(v) for v in labels.tolist()))
        if len(uniq) < 2:
            break
        cents = {
            lab: l2_normalize(x[labels == lab].mean(axis=0, keepdims=True))[0]
            for lab in uniq
            if np.any(labels == lab)
        }
        updated = labels.copy()
        flips = 0
        for i in range(labels.shape[0]):
            current = int(labels[i])
            sims = {lab: float(x[i] @ cents[lab]) for lab in cents}
            best = max(sims, key=sims.get)
            if best != current and sims[best] - sims.get(current, -1.0) >= min_margin:
                updated[i] = best
                flips += 1
        labels = updated
        flips_total += flips
        if flips == 0:
            break
    used = sorted(set(int(v) for v in labels.tolist()))
    remap = {old: i for i, old in enumerate(used)}
    labels = np.asarray([remap[int(v)] for v in labels], dtype=np.int64)
    return labels, flips_total


# Two halves of one person's voice stay alike, and two people's do not. Cosine similarity of
# the halves in eight public lessons: one person 0.88 to 0.89 (0.70 with some students mixed
# in), two or more people 0.08 to 0.46. Any limit from 0.45 to 0.55 gives nearly the same voices.
SAME_VOICE = 0.55
MIN_VOICE_WINDOWS = 8
MIN_STEADINESS = 0.5
REJOIN_VOICE = 0.75
MOVE_MARGIN = 0.05


def _best_halves(x: np.ndarray, *, seed: int = 0, tries: int = 8) -> np.ndarray | None:
    """The clearest division of some windows into two groups."""
    rng = np.random.default_rng(seed)
    best: tuple[float, np.ndarray] | None = None
    for attempt in range(tries):
        a = int(np.argmin(x @ x[int(rng.integers(len(x)))]))
        b = int(np.argmin(x @ x[a]))
        labels, _ = spherical_kmeans(x, 2, init_centroids=np.stack([x[a], x[b]]), seed=attempt)
        if len(set(labels.tolist())) == 2:
            clear = float(silhouette_scores(x, labels))
            if best is None or clear > best[0]:
                best = (clear, labels)
    return None if best is None else best[1]


def _centre(x: np.ndarray) -> np.ndarray:
    return l2_normalize(x.mean(axis=0, keepdims=True))[0]


def _steadiness(starts_s: np.ndarray, halves: np.ndarray) -> float:
    """
    How rarely neighbouring windows change group, from 0 (as by chance) to 1 (never).

    People speak in turns, so two real voices alternate slowly. Noise flickers.
    """
    near = np.diff(starts_s) <= 0.8
    if not near.any():
        return 1.0
    kept = float((halves[1:] == halves[:-1])[near].mean())
    share = float(halves.mean())
    chance = share**2 + (1 - share) ** 2
    return (kept - chance) / max(1e-9, 1 - chance)


def split_mixed_voices(x: np.ndarray, labels: np.ndarray, starts_s: np.ndarray) -> np.ndarray:
    """
    Take apart groups that hold more than one person.

    The silhouette score prefers "teacher against everyone else", so several students became
    one voice, and that voice could outweigh the teacher. Each group is halved again and again
    while its halves sound like different people. Halves of one person that end up in two
    places are joined again.
    """
    waiting = [np.flatnonzero(labels == k) for k in sorted(set(labels.tolist()))]
    voices: list[np.ndarray] = []
    while waiting:
        members = waiting.pop()
        halves = _best_halves(x[members]) if len(members) >= 2 * MIN_VOICE_WINDOWS else None
        if halves is not None and np.bincount(halves, minlength=2).min() >= MIN_VOICE_WINDOWS:
            alike = float(_centre(x[members[halves == 0]]) @ _centre(x[members[halves == 1]]))
            if alike < SAME_VOICE and _steadiness(starts_s[members], halves) >= MIN_STEADINESS:
                waiting += [members[halves == 0], members[halves == 1]]
                continue
        voices.append(members)
    while len(voices) > 1:
        centres = np.stack([_centre(x[members]) for members in voices])
        alike = centres @ centres.T
        np.fill_diagonal(alike, -1.0)
        a, b = sorted(int(i) for i in np.unravel_index(int(np.argmax(alike)), alike.shape))
        if alike[a, b] < REJOIN_VOICE:
            break
        voices[a] = np.sort(np.concatenate([voices[a], voices.pop(b)]))
    out = np.zeros(len(x), dtype=np.int64)
    for number, members in enumerate(sorted(voices, key=len, reverse=True)):
        out[members] = number
    return out


def move_to_nearest_voice(x: np.ndarray, labels: np.ndarray, *, rounds: int = 3) -> np.ndarray:
    """Hand a window over when another voice fits clearly better. Never empties a voice."""
    out = labels.copy()
    for _ in range(rounds):
        names = sorted(set(out.tolist()))
        if len(names) < 2:
            break
        fit = x @ np.stack([_centre(x[out == k]) for k in names]).T
        own = fit[np.arange(len(x)), [names.index(k) for k in out.tolist()]]
        moved = np.where(fit.max(axis=1) - own > MOVE_MARGIN, np.asarray(names)[fit.argmax(axis=1)], out)
        if len(set(moved.tolist())) < len(names) or (moved == out).all():
            break
        out = moved
    return out


def cluster_embeddings(
    embeddings: np.ndarray,
    *,
    speaker_count: str = "auto",
    oracle_k: int | None = None,
    k_max: int = 12,
    max_cluster_windows: int = 300,
    seed: int = 0,
    window_durations_s: np.ndarray | None = None,
    window_starts_s: np.ndarray | None = None,
    window_ends_s: np.ndarray | None = None,
    absorb_small: bool = True,
    absorb_opening: bool = True,
    peel_outliers: bool = True,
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

    def _labels_for_cut(cut_k: int) -> tuple[np.ndarray, bool]:
        cut_k = max(1, min(int(cut_k), n_sub))
        sub_labels = labels_from_history(n_sub, history, cut_k)
        cents = _centroids(x, sub_labels, cut_k)
        cut_labels = _assign_nearest(x_all, cents)
        refined = False
        # Classroom accuracy: spherical k-means refine (JEDM 2025) only when AHC
        # separation is weak. Strong clusters (e.g. clear teacher/student) regress
        # teacher talk-time if forcibly re-seeded.
        sil_ahc = float(silhouette_scores(x, sub_labels)) if cut_k >= 2 else 0.0
        if cut_k >= 2 and n >= cut_k and sil_ahc < WEAK_SEPARATION:
            km_labels, _km_cents = spherical_kmeans(
                x_all, cut_k, init_centroids=cents, seed=seed
            )
            # Keep refine only when it does not collapse a real cluster.
            if len(set(km_labels.tolist())) >= min(cut_k, 2):
                cut_labels = km_labels
                refined = True
        used_local = sorted(set(cut_labels.tolist()))
        remap_local = {old: i for i, old in enumerate(used_local)}
        cut_labels = np.asarray([remap_local[int(v)] for v in cut_labels], dtype=np.int64)
        return cut_labels, refined

    def _postprocess(cut_labels: np.ndarray) -> np.ndarray:
        out = cut_labels
        if absorb_small:
            out = absorb_small_clusters(
                x_all,
                out,
                durations_s=window_durations_s,
            )
        if (
            absorb_opening
            and window_starts_s is not None
            and window_ends_s is not None
        ):
            out = absorb_opening_outlier_clusters(
                x_all,
                out,
                window_starts_s,
                window_ends_s,
            )
        return out

    labels, refined = _labels_for_cut(k)
    if refined and "+kmeans" not in method:
        method = f"{method}+kmeans"
    labels = _postprocess(labels)

    # Auto-K can prefer a cut whose only extra cluster is short noise. MCS then
    # absorbs that noise and collapses a recording that still contains distinct
    # speakers at a deeper cut. Re-score candidate cuts after MCS and keep a
    # multi-speaker partition only when the surviving clusters separate.
    if speaker_count == "auto" and len(set(labels.tolist())) <= 1 and n_sub >= 2:
        k_cap = max(1, min(k_max, n_sub, max(2, n_sub // 6)))
        best: tuple[float, float, int, np.ndarray, bool] | None = None
        for cand in range(2, k_cap + 1):
            cand_labels, cand_refined = _labels_for_cut(cand)
            cand_labels = _postprocess(cand_labels)
            surviving = len(set(cand_labels.tolist()))
            if surviving < 2:
                continue
            sil = float(silhouette_scores(x_all[idx], cand_labels[idx]))
            # A deeper cut may only replace a one-speaker answer when the voices are
            # clearly apart. At 0.05 this split a single lecturer into two people.
            if sil < WEAK_SEPARATION:
                continue
            adj = sil - 0.05 * max(0, surviving - 1)
            if best is None or adj > best[0] or (abs(adj - best[0]) <= 1e-9 and sil > best[1]):
                best = (adj, sil, surviving, cand_labels, cand_refined)
        if best is not None:
            labels = best[3]
            k = best[2]
            if best[4] and "+kmeans" not in method:
                method = f"{method}+kmeans"
            method = f"{method}+mcs_stable_k"

    # Phase 11: peel far islands from the dominant speaker only when a real
    # second speaker is still missing (K=1, or K=2 with a tiny residual).
    # If a substantial non-dominant cluster already exists (typical of C),
    # peeling oversplits and regresses speaker count.
    if (
        peel_outliers
        and window_starts_s is not None
        and window_ends_s is not None
        and speaker_count == "auto"
    ):
        before_k = len(set(labels.tolist()))
        durs_all = (
            np.asarray(window_durations_s, dtype=np.float64)
            if window_durations_s is not None
            else np.ones(labels.shape[0], dtype=np.float64)
        )
        mass_by = {
            lab: float(durs_all[labels == lab].sum())
            for lab in set(labels.tolist())
        }
        dom = max(mass_by, key=mass_by.get)
        # Absolute residual mass (not fraction of window-duration sum): overlapping
        # embedding windows inflate totals and would falsely treat a real second
        # speaker as "tiny" (C regression).
        non_dom = float(sum(v for lab, v in mass_by.items() if lab != dom))
        needs_peel = before_k <= 1 or (before_k == 2 and non_dom < 12.0)
        if needs_peel and _silhouette_supports_extra_speaker(scores, max(before_k, 1)):
            labels = peel_low_cosine_islands(
                x_all,
                labels,
                window_starts_s,
                window_ends_s,
            )
            if len(set(labels.tolist())) > before_k:
                method = f"{method}+peel"
                if absorb_small:
                    labels = absorb_small_clusters(
                        x_all,
                        labels,
                        durations_s=window_durations_s,
                    )

    if speaker_count == "auto" and window_starts_s is not None:
        before = len(set(labels.tolist()))
        labels = move_to_nearest_voice(x_all, split_mixed_voices(x_all, labels, np.asarray(window_starts_s)))
        if len(set(labels.tolist())) != before:
            method = f"{method}+split"

    labels, refine_flips = refine_assigned_clusters(x_all, labels)
    if refine_flips:
        method = f"{method}+centroid_refine"
    if speaker_count == "auto" and window_starts_s is not None:
        from classroom_analytics.pipeline.voice_turns import split_merged_people

        before = len(set(labels.tolist()))
        labels = split_merged_people(x_all, labels, np.asarray(window_starts_s, dtype=np.float64))
        if len(set(labels.tolist())) != before:
            method = f"{method}+turn_split"
    used = sorted(set(labels.tolist()))
    remap = {old: i for i, old in enumerate(used)}
    labels = np.asarray([remap[int(v)] for v in labels], dtype=np.int64)
    k_eff = len(used)
    if absorb_small or absorb_opening:
        if "+mcs" not in method:
            method = f"{method}+mcs"
    # Silhouette on the same subsample used for K selection (labels aligned to idx).
    sil = (
        float(silhouette_scores(x_all[idx], labels[idx]))
        if k_eff >= 2
        else 0.0
    )

    return ClusteringResult(
        labels=labels,
        k=k_eff,
        method=method,
        silhouette=sil,
        scores_by_k=scores,
        n_clustered=n_sub,
        n_assigned=n,
    )
