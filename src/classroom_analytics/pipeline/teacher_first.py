"""Teacher-first diarization (Phase 12 experimental).

Teacher talk-time is derived from teacher-vs-not classification and does **not**
depend on student cluster count. Student clustering runs only on non-teacher windows.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from classroom_analytics.pipeline.clustering import (
    ClusteringResult,
    cluster_embeddings,
    l2_normalize,
)
from classroom_analytics.pipeline.timeline import SpeakerSegment, build_timeline
from classroom_analytics.pipeline.windows import SpeechWindow


@dataclass(frozen=True)
class TeacherFirstResult:
    window_labels: np.ndarray  # per-window: 0=teacher, >0 student cluster, -1 uncertain
    role_map: dict[str, str]  # SPK_* roles before mentor remap
    teacher_speaker_id: str
    segments: list[SpeakerSegment]
    teacher_talk_s: float
    student_talk_s: float
    num_students: int
    teacher_threshold: float
    method: str
    clustering: ClusteringResult | None


def _teacher_prior_scores(
    *,
    starts: np.ndarray,
    durations: np.ndarray,
    early_s: float = 120.0,
) -> np.ndarray:
    """Multi-signal prior (not identity). Higher → more likely teacher window."""
    n = durations.shape[0]
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    dur_n = durations / max(float(durations.max()), 1e-9)
    early = np.clip(1.0 - (starts / max(early_s, 1.0)), 0.0, 1.0)
    # Relative mass: long windows that also appear early score higher.
    return 0.55 * dur_n + 0.30 * early + 0.15 * (dur_n * early)


def build_teacher_profile(
    embeddings: np.ndarray,
    scores: np.ndarray,
    *,
    top_frac: float = 0.25,
    min_windows: int = 4,
    max_windows: int = 40,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (normalized profile vector, indices used)."""
    x = l2_normalize(embeddings)
    n = x.shape[0]
    if n == 0:
        return np.zeros(192, dtype=np.float64), np.zeros(0, dtype=np.int64)
    k = max(min_windows, int(round(top_frac * n)))
    k = min(max_windows, k, n)
    idxs = np.argsort(-scores)[:k]
    # Outlier reject: drop windows far from median of candidates.
    cand = x[idxs]
    med = l2_normalize(np.median(cand, axis=0, keepdims=True))[0]
    sims = cand @ med
    keep = idxs[sims >= float(np.median(sims)) - 0.05]
    if keep.size < min(3, k):
        keep = idxs
    profile = l2_normalize(x[keep].mean(axis=0, keepdims=True))[0]
    return profile, keep.astype(np.int64)


def classify_vs_teacher(
    embeddings: np.ndarray,
    profile: np.ndarray,
    *,
    teacher_min: float = 0.55,
    uncertain_min: float = 0.42,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Returns (class_code, cosine_sim).
    class_code: 1=teacher, 0=non-teacher, -1=uncertain
    """
    x = l2_normalize(embeddings)
    p = l2_normalize(profile.reshape(1, -1))[0]
    sims = x @ p
    codes = np.zeros(sims.shape[0], dtype=np.int64)
    codes[sims >= teacher_min] = 1
    codes[sims < uncertain_min] = 0
    mid = (sims >= uncertain_min) & (sims < teacher_min)
    codes[mid] = -1
    return codes, sims


def profile_from_heaviest_cluster(
    embeddings: np.ndarray,
    durations: np.ndarray,
    *,
    seed_clustering: ClusteringResult,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Teacher seed = mean embedding of the heaviest speech cluster."""
    x = l2_normalize(embeddings)
    labels = np.asarray(seed_clustering.labels, dtype=np.int64)
    mass: dict[int, float] = {}
    for lab in set(int(v) for v in labels):
        mass[lab] = float(durations[labels == lab].sum())
    teacher_lab = max(mass, key=lambda L: (mass[L], -L))
    idxs = np.flatnonzero(labels == teacher_lab)
    profile = l2_normalize(x[idxs].mean(axis=0, keepdims=True))[0]
    return profile, idxs.astype(np.int64), int(teacher_lab)


def peel_teacher_outliers(
    codes: np.ndarray,
    sims: np.ndarray,
    *,
    durations: np.ndarray | None = None,
    max_peel_frac: float = 0.08,
    mad_k: float = 2.5,
    max_student_share: float = 0.18,
) -> tuple[np.ndarray, int]:
    """
    Move lowest-similarity teacher windows to non-teacher.

    Caps both window fraction and resulting student **duration** share so
    teacher talk-time gains are not undone by aggressive peeling.
    """
    out = codes.copy()
    teacher = np.flatnonzero(out == 1)
    if teacher.size < 8:
        return out, 0
    durs = (
        np.asarray(durations, dtype=np.float64)
        if durations is not None
        else np.ones(out.shape[0], dtype=np.float64)
    )
    total = float(durs.sum()) + 1e-12
    student0 = float(durs[out != 1].sum() / total)
    # If seed already has enough non-teacher mass, only tiny outlier peel.
    peel_frac = max_peel_frac if student0 < 0.06 else min(0.04, max_peel_frac)
    t_sims = sims[teacher]
    med = float(np.median(t_sims))
    mad = float(np.median(np.abs(t_sims - med))) + 1e-9
    floor = med - mad_k * mad
    order = teacher[np.argsort(sims[teacher])]
    budget = max(0, int(round(peel_frac * teacher.size)))
    peeled = 0
    for idx in order:
        if peeled >= budget:
            break
        if float(sims[idx]) >= floor:
            break
        # Duration cap: stop before student share exceeds max_student_share.
        trial_student = student0 + float(durs[idx] / total)
        if trial_student > max_student_share:
            break
        out[idx] = 0
        student0 = trial_student
        peeled += 1
    return out, peeled


def adaptive_teacher_threshold(
    sims: np.ndarray,
    durations: np.ndarray,
    *,
    target_share: float = 0.62,
    floor: float = 0.12,
    ceiling: float = 0.85,
) -> float:
    """
    Choose cosine threshold so ~target_share of window *duration* is teacher.

    Fixed-length classroom windows make a fixed 0.55 threshold brittle when the
    seed profile is good but absolute cosine scale is modest.
    """
    if sims.size == 0:
        return floor
    order = np.argsort(-sims)
    cum = np.cumsum(durations[order])
    total = float(durations.sum()) + 1e-12
    target = float(np.clip(target_share, 0.2, 0.9)) * total
    idx = int(np.searchsorted(cum, target, side="left"))
    idx = min(max(idx, 0), order.size - 1)
    t = float(sims[order[idx]])
    return float(np.clip(t, floor, ceiling))


def union_interval_duration(intervals: list[tuple[float, float]]) -> float:
    """Non-overlapping coverage of [start, end) intervals (handles hop overlap)."""
    if not intervals:
        return 0.0
    ordered = sorted((float(a), float(b)) for a, b in intervals if b > a)
    if not ordered:
        return 0.0
    total = 0.0
    cur_s, cur_e = ordered[0]
    for s, e in ordered[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s
            cur_s, cur_e = s, e
    total += cur_e - cur_s
    return float(total)


def run_teacher_first(
    embeddings: np.ndarray,
    windows: list[SpeechWindow],
    *,
    duration_s: float,
    teacher_min: float | None = None,
    uncertain_min: float = 0.08,
    early_s: float = 120.0,
    speaker_count: str = "auto",
    oracle_k: int | None = None,
) -> TeacherFirstResult:
    """
    Teacher-first path:

    1. Coarse cluster all windows; seed teacher profile from heaviest cluster
       (fixed-length windows make early/duration priors unreliable alone).
    2. Also build a prior-based profile; keep the seed whose adaptive threshold
       yields higher mean in-teacher similarity.
    3. Classify teacher vs not with an adaptive cosine threshold.
    4. Cluster **only** non-teacher windows into students.

    Teacher talk-time is the union of teacher-labeled windows and does not
    depend on student K.
    """
    # P2 leaves windows with too little voiced audio as zero vectors. They carry no
    # speaker information, so they stay unlabelled instead of forming a cluster.
    voiced = np.linalg.norm(embeddings, axis=1) > 1e-9 if embeddings.shape[0] else np.zeros(0, dtype=bool)
    if embeddings.shape[0] and not np.all(voiced):
        kept = np.flatnonzero(voiced)
        partial = run_teacher_first(
            embeddings[kept],
            [windows[i] for i in kept],
            duration_s=duration_s,
            teacher_min=teacher_min,
            uncertain_min=uncertain_min,
            early_s=early_s,
            speaker_count=speaker_count,
            oracle_k=oracle_k,
        )
        labels = np.full(embeddings.shape[0], -1, dtype=np.int64)
        labels[kept] = partial.window_labels
        return replace(partial, window_labels=labels)

    n = embeddings.shape[0]
    starts = np.asarray([w.start_s for w in windows], dtype=np.float64)
    durations = np.asarray([w.duration_s for w in windows], dtype=np.float64)
    ends = np.asarray([w.end_s for w in windows], dtype=np.float64)

    if n == 0:
        return TeacherFirstResult(
            window_labels=np.zeros(0, dtype=np.int64),
            role_map={},
            teacher_speaker_id="SPK_00",
            segments=[],
            teacher_talk_s=0.0,
            student_talk_s=0.0,
            num_students=0,
            teacher_threshold=teacher_min or 0.55,
            method="teacher_first",
            clustering=None,
        )

    # Coarse seed clustering for teacher identity — always auto so teacher talk
    # does not change when the caller varies student K (auto vs fixed2).
    seed = cluster_embeddings(
        embeddings,
        speaker_count="auto",
        oracle_k=None,
        window_durations_s=durations,
        window_starts_s=starts,
        window_ends_s=ends,
    )
    mass_profile, mass_idxs, teacher_lab = profile_from_heaviest_cluster(
        embeddings, durations, seed_clustering=seed
    )
    total_mass = float(durations.sum()) + 1e-12
    heaviest_share = float(durations[mass_idxs].sum() / total_mass)

    unc = uncertain_min
    labels_seed = np.asarray(seed.labels, dtype=np.int64)
    # K=1 → all teacher. High-mass teacher cluster → trust seed membership
    # (avoids adaptive threshold carving teacher talk down to ~60%).
    if seed.k <= 1:
        codes = np.ones(n, dtype=np.int64)
        teacher_idxs = np.arange(n, dtype=np.int64)
        teacher_talk_s = union_interval_duration(
            [(float(starts[i]), float(ends[i])) for i in teacher_idxs]
        )
        profile = mass_profile
        thr = 0.0
        sims = np.ones(n, dtype=np.float64)
    elif heaviest_share >= 0.80:
        codes = np.where(labels_seed == teacher_lab, 1, 0).astype(np.int64)
        profile = mass_profile
        x = l2_normalize(embeddings)
        p = l2_normalize(profile.reshape(1, -1))[0]
        sims = x @ p
        # Mild peel only when the teacher cluster is not overwhelmingly dominant.
        # At share>=0.90, peeling quickly inflates student talk and hurts teacher
        # talk-time (measured on C); keep seed membership instead.
        peeled_n = 0
        if heaviest_share < 0.90:
            codes, peeled_n = peel_teacher_outliers(
                codes, sims, durations=durations, max_peel_frac=0.08, mad_k=2.5
            )
        teacher_idxs = np.flatnonzero(codes == 1)
        teacher_talk_s = union_interval_duration(
            [(float(starts[i]), float(ends[i])) for i in teacher_idxs]
        )
        thr = float(sims[teacher_idxs].min()) if teacher_idxs.size else 0.0
        _ = peeled_n
    else:
        prior_scores = _teacher_prior_scores(
            starts=starts, durations=durations, early_s=early_s
        )
        prior_profile, _prior_idxs = build_teacher_profile(embeddings, prior_scores)
        # Target teacher share from heaviest-cluster mass (not a fixed 62%).
        target_share = float(np.clip(heaviest_share, 0.40, 0.90))

        def _score_profile(profile: np.ndarray) -> tuple[float, np.ndarray, float]:
            x = l2_normalize(embeddings)
            p = l2_normalize(profile.reshape(1, -1))[0]
            sims_local = x @ p
            thr_local = (
                float(teacher_min)
                if teacher_min is not None
                else adaptive_teacher_threshold(
                    sims_local, durations, target_share=target_share
                )
            )
            teacher_mask = sims_local >= thr_local
            if not np.any(teacher_mask):
                return -1.0, sims_local, thr_local
            mean_in = float(sims_local[teacher_mask].mean())
            share = float(durations[teacher_mask].sum() / total_mass)
            score = mean_in + 0.2 * (1.0 - abs(share - target_share))
            return score, sims_local, thr_local

        s_mass, sims_mass, thr_mass = _score_profile(mass_profile)
        s_prior, sims_prior, thr_prior = _score_profile(prior_profile)
        if s_mass >= s_prior:
            profile, sims, thr = mass_profile, sims_mass, thr_mass
        else:
            profile, sims, thr = prior_profile, sims_prior, thr_prior

        unc = min(uncertain_min, max(thr * 0.85, thr - 0.05))
        teacher_idxs = np.flatnonzero(sims >= thr)
        codes = np.zeros(n, dtype=np.int64)
        codes[sims >= thr] = 1
        codes[sims < unc] = 0
        codes[(sims >= unc) & (sims < thr)] = -1

        teacher_talk_s = union_interval_duration(
            [(float(starts[i]), float(ends[i])) for i in teacher_idxs]
        )

        # Fallback: if teacher share collapsed, use heaviest seed cluster directly.
        speech_union = union_interval_duration(
            [(float(starts[i]), float(ends[i])) for i in range(n)]
        )
        if speech_union > 1e-6 and teacher_talk_s / speech_union < 0.30:
            labels = np.asarray(seed.labels, dtype=np.int64)
            codes = np.where(labels == teacher_lab, 1, 0).astype(np.int64)
            teacher_idxs = np.flatnonzero(codes == 1)
            teacher_talk_s = union_interval_duration(
                [(float(starts[i]), float(ends[i])) for i in teacher_idxs]
            )

    non_teacher = np.flatnonzero(codes != 1)
    window_labels = np.full(n, -1, dtype=np.int64)
    window_labels[codes == 1] = 0

    clustering: ClusteringResult | None = None
    num_students = 0
    if non_teacher.size > 0:
        sub_emb = embeddings[non_teacher]
        # Student K is independent: auto/fixed only on residual windows.
        student_count = speaker_count
        student_oracle = oracle_k
        if speaker_count == "fixed2":
            # One slot was teacher → at most 1 student under fixed2 classroom prior.
            student_count = "fixed2"
        clustering = cluster_embeddings(
            sub_emb,
            speaker_count=student_count,  # type: ignore[arg-type]
            oracle_k=student_oracle,
            window_durations_s=durations[non_teacher],
            window_starts_s=starts[non_teacher],
            window_ends_s=ends[non_teacher],
        )
        for i, lab in enumerate(clustering.labels):
            window_labels[non_teacher[i]] = int(lab) + 1
        num_students = int(clustering.k)

    spk_labels = window_labels.copy()
    if np.any(spk_labels < 0):
        x = l2_normalize(embeddings)
        p = l2_normalize(profile.reshape(1, -1))[0]
        for i in np.flatnonzero(spk_labels < 0):
            if float(x[i] @ p) >= unc:
                spk_labels[i] = 0
            elif num_students > 0:
                stud = np.flatnonzero(spk_labels > 0)
                if stud.size:
                    cents = []
                    labs = sorted(set(int(v) for v in spk_labels[stud]))
                    for lab in labs:
                        mask = spk_labels == lab
                        cents.append(
                            (
                                lab,
                                l2_normalize(x[mask].mean(axis=0, keepdims=True))[0],
                            )
                        )
                    best = max(cents, key=lambda t: float(x[i] @ t[1]))
                    spk_labels[i] = best[0]
                else:
                    spk_labels[i] = 0
            else:
                spk_labels[i] = 0

    segments = build_timeline(
        windows, spk_labels, duration_s=duration_s, merge_gap_s=0.45
    )

    role_map: dict[str, str] = {"SPK_00": "teacher"}
    for k in range(1, num_students + 1):
        role_map[f"SPK_{k:02d}"] = "student"

    for seg in segments:
        if seg.speaker_id not in role_map:
            role_map[seg.speaker_id] = (
                "unknown"
                if seg.speaker_id == "OVERLAP"
                else ("student" if seg.speaker_id != "SPK_00" else "teacher")
            )

    student_talk_s = float(
        sum(
            seg.end_s - seg.start_s
            for seg in segments
            if role_map.get(seg.speaker_id) == "student"
        )
    )

    return TeacherFirstResult(
        window_labels=spk_labels,
        role_map=role_map,
        teacher_speaker_id="SPK_00",
        segments=segments,
        teacher_talk_s=teacher_talk_s,
        student_talk_s=student_talk_s,
        num_students=num_students,
        teacher_threshold=float(thr),
        method="teacher_first",
        clustering=clustering,
    )


def biggest_cluster_teacher(
    embeddings: np.ndarray,
    windows: list[SpeechWindow],
    clustering: ClusteringResult,
    *,
    duration_s: float,
    durations: np.ndarray,
) -> tuple[dict[str, str], str, list[SpeakerSegment]]:
    """Baseline B: label heaviest speech cluster as teacher."""
    labels = clustering.labels
    mass: dict[int, float] = {}
    for lab in set(int(x) for x in labels):
        mass[lab] = float(durations[labels == lab].sum())
    teacher_lab = max(mass, key=lambda L: (mass[L], -L))
    segments = build_timeline(
        windows, labels, duration_s=duration_s, merge_gap_s=0.45
    )
    # Map cluster id → SPK
    # timeline already uses SPK from labels via build_timeline - check how labels map
    from classroom_analytics.pipeline.timeline import speaker_totals

    # rebuild role map from segment SPK ids by matching talk mass
    totals = speaker_totals(segments)
    if not totals:
        return {}, "SPK_00", segments
    teacher_spk = max(totals, key=lambda s: (totals[s], s))
    # Prefer SPK matching teacher_lab if naming is SPK_{lab:02d}
    candidate = f"SPK_{teacher_lab:02d}"
    if candidate in totals:
        teacher_spk = candidate
    role_map = {spk: ("teacher" if spk == teacher_spk else "student") for spk in totals}
    return role_map, teacher_spk, segments
