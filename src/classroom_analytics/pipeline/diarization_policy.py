"""Choose diarization strategy from recording cues (no forbidden diarizers)."""

from __future__ import annotations

from typing import Any


def resolve_diarization_mode(
    requested: str,
    *,
    recovery_stats: dict[str, Any] | None = None,
    clustering_k: int | None = None,
    clustering_silhouette: float | None = None,
) -> str:
    """
    ``auto`` picks teacher_first for interactive classrooms where hybrid VAD
    recovered substantial speech and legacy clustering looks under-separated.

    Measured on yt_rec_b: teacher_first recovers correct K=3 vs legacy K=2.
    Lecture-like A (no recovery gain) stays on legacy.
    """
    if requested != "auto":
        return requested

    stats = recovery_stats or {}
    before = float(stats.get("speech_s_before") or 0.0)
    after = float(stats.get("speech_s_after") or 0.0)
    gain = (after - before) / max(before, 1.0)
    sil = clustering_silhouette
    k = clustering_k

    interactive = gain >= 0.04  # ≥4% speech recovered after ASR/energy
    weak_sep = sil is not None and float(sil) < 0.22
    under_clustered = k is not None and int(k) <= 2 and interactive

    if under_clustered or (interactive and weak_sep):
        return "teacher_first"
    return "legacy"
