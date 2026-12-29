"""Teacher-microphone activity checks for mixed classroom audio.

A silent teacher microphone while the mixed recording still contains speech is
evidence that the local teacher is not the current talker. It is not proof of
student identity. The check is skipped when the microphone track is missing,
misaligned, or mostly silent.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from classroom_analytics.pipeline.clustering import l2_normalize
from classroom_analytics.pipeline.windows import SpeechWindow


def _rms(waveform: np.ndarray, sample_rate: int, start_s: float, end_s: float) -> float:
    i0 = max(0, int(round(start_s * sample_rate)))
    i1 = min(int(waveform.shape[0]), max(i0 + 1, int(round(end_s * sample_rate))))
    clip = waveform[i0:i1]
    if clip.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(clip), dtype=np.float64)))


def microphone_alignment(
    mixed: np.ndarray,
    mic: np.ndarray,
    sample_rate: int,
    *,
    max_lag_s: float = 0.4,
) -> dict[str, float | bool]:
    """Compare 10 ms energy envelopes. Returns whether the tracks are usable together."""
    hop = max(1, int(round(0.01 * sample_rate)))
    n = min(int(mixed.shape[0]), int(mic.shape[0]))
    if n < sample_rate:
        return {"usable": False, "correlation": 0.0, "lag_s": 0.0, "mic_active_frac": 0.0}
    mix_env = np.sqrt(np.convolve(np.square(mixed[:n]), np.ones(hop) / hop, mode="valid"))[::hop]
    mic_env = np.sqrt(np.convolve(np.square(mic[:n]), np.ones(hop) / hop, mode="valid"))[::hop]
    m = min(mix_env.size, mic_env.size)
    mix_env = mix_env[:m]
    mic_env = mic_env[:m]
    max_lag = max(1, int(round(max_lag_s / 0.01)))
    best_corr = -1.0
    best_lag = 0
    for lag in range(-max_lag, max_lag + 1):
        if lag < 0:
            a, b = mix_env[-lag:], mic_env[: m + lag]
        elif lag > 0:
            a, b = mix_env[: m - lag], mic_env[lag:]
        else:
            a, b = mix_env, mic_env
        if a.size < 20:
            continue
        a = a - a.mean()
        b = b - b.mean()
        denom = float(np.linalg.norm(a) * np.linalg.norm(b)) + 1e-9
        corr = float(np.dot(a, b) / denom)
        if corr > best_corr:
            best_corr = corr
            best_lag = lag
    active = float(np.mean(mic_env > 0.012)) if mic_env.size else 0.0
    usable = best_corr >= 0.25 and active >= 0.08
    return {
        "usable": usable,
        "correlation": round(best_corr, 4),
        "lag_s": round(best_lag * 0.01, 3),
        "mic_active_frac": round(active, 4),
    }


def refine_labels_with_microphone(
    embeddings: np.ndarray,
    labels: np.ndarray,
    windows: list[SpeechWindow],
    mixed_waveform: np.ndarray,
    mic_waveform: np.ndarray,
    sample_rate: int,
    *,
    mic_quiet_rms: float = 0.012,
    mixed_speech_rms: float = 0.02,
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Move mixed-speech windows off the microphone speaker when that microphone is quiet.

    Windows stay unchanged when the microphone check is not usable. A quiet-mic
    window is reassigned only to another existing cluster. It is not given a new
    speaker id, and an active microphone never forces a window onto the teacher.
    """
    labels = np.asarray(labels, dtype=np.int64).copy()
    info: dict[str, Any] = {"applied": False, "reassigned_windows": 0, "uncertain_windows": 0}
    align = microphone_alignment(mixed_waveform, mic_waveform, sample_rate)
    info.update(align)
    if not align["usable"] or labels.size == 0 or len(windows) != labels.size:
        info["reason"] = "microphone reference was missing, silent, or not aligned"
        return labels, info

    mic_rms = np.asarray(
        [_rms(mic_waveform, sample_rate, w.start_s, w.end_s) for w in windows],
        dtype=np.float64,
    )
    mix_rms = np.asarray(
        [_rms(mixed_waveform, sample_rate, w.start_s, w.end_s) for w in windows],
        dtype=np.float64,
    )
    active = mic_rms >= mic_quiet_rms
    if int(active.sum()) < 3:
        info["reason"] = "too few microphone-active windows"
        return labels, info

    scores: dict[int, float] = {}
    for lab in sorted(set(int(v) for v in labels.tolist() if int(v) >= 0)):
        mask = labels == lab
        scores[lab] = float(active[mask].mean()) if np.any(mask) else 0.0
    ranked = sorted(scores, key=scores.get, reverse=True)
    mic_cluster = ranked[0]
    runner_up = scores[ranked[1]] if len(ranked) > 1 else 0.0
    if scores[mic_cluster] < 0.45 or scores[mic_cluster] - runner_up < 0.15:
        info["reason"] = "no cluster clearly matches microphone-active windows"
        info["cluster_active_share"] = {str(k): round(v, 3) for k, v in scores.items()}
        return labels, info

    x = l2_normalize(embeddings)
    others = [lab for lab in scores if lab != mic_cluster]
    if not others:
        info["reason"] = "only one speaker cluster was available"
        return labels, info
    cents = {
        lab: l2_normalize(x[labels == lab].mean(axis=0, keepdims=True))[0]
        for lab in others
        if np.any(labels == lab)
    }
    reassigned = 0
    uncertain = 0
    for i, lab in enumerate(labels.tolist()):
        if int(lab) != mic_cluster:
            continue
        if mic_rms[i] >= mic_quiet_rms or mix_rms[i] < mixed_speech_rms:
            continue
        sims = {other: float(x[i] @ cents[other]) for other in cents}
        best = max(sims, key=sims.get)
        # Require the other cluster to be a plausible match. A weak score stays
        # with the current label and is only marked uncertain by the caller.
        if sims[best] >= 0.28:
            labels[i] = best
            reassigned += 1
        else:
            uncertain += 1
    info.update(
        {
            "applied": True,
            "mic_cluster": int(mic_cluster),
            "reassigned_windows": reassigned,
            "uncertain_windows": uncertain,
            "cluster_active_share": {str(k): round(v, 3) for k, v in scores.items()},
            "reason": "quiet microphone windows were not kept on the microphone speaker",
        }
    )
    return labels, info
