"""P2 orchestration: windows → ECAPA → own clustering → speaker timeline."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from classroom_analytics.audio import AudioData
from classroom_analytics.pipeline.clustering import ClusteringResult, cluster_embeddings
from classroom_analytics.pipeline.embeddings import ECAPA_SOURCE, embed_waveforms
from classroom_analytics.pipeline.timeline import (
    SpeakerSegment,
    build_timeline,
    speaker_totals,
)
from classroom_analytics.pipeline.vad import VadSegment
from classroom_analytics.pipeline.windows import (
    SpeechWindow,
    extract_window_waveforms,
    make_windows,
    voiced_duration_s,
    window_rms,
)

SpeakerCountMode = Literal["auto", "fixed2", "oracle"]


@dataclass
class P2Artifacts:
    recording_id: str
    out_dir: Path
    windows: list[SpeechWindow]
    clustering: ClusteringResult
    segments: list[SpeakerSegment]
    timings_s: dict[str, float]
    speaker_count_mode: str
    embeddings: np.ndarray | None = None

    @property
    def speakers_path(self) -> Path:
        return self.out_dir / "speakers.json"

    @property
    def timeline_path(self) -> Path:
        return self.out_dir / "timeline.json"

    @property
    def summary_path(self) -> Path:
        return self.out_dir / "p2_summary.json"


def run_p2(
    audio: AudioData,
    vad_segments: list[VadSegment],
    out_dir: Path,
    *,
    recording_id: str,
    speaker_count: SpeakerCountMode = "auto",
    oracle_k: int | None = None,
    window_s: float = 1.5,
    hop_s: float = 0.75,
    min_window_s: float = 0.5,
    min_rms: float = 1e-4,
    k_max: int = 12,
    max_cluster_windows: int = 300,
    ecapa_savedir: Path | None = None,
    ecapa_batch_size: int = 64,
    teacher_mic: AudioData | None = None,
    min_voiced_s: float = 0.0,
) -> P2Artifacts:
    """
    Run P2 and write speakers.json, timeline.json, p2_summary.json.

    Does not call ready-made diarization — only ECAPA embeddings + our clustering.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    timings: dict[str, float] = {}

    t = time.perf_counter()
    windows = make_windows(
        vad_segments,
        window_s=window_s,
        hop_s=hop_s,
        min_window_s=min_window_s,
    )
    wavs = extract_window_waveforms(audio.waveform, audio.sample_rate, windows)
    window_quality = [window_rms(w) for w in wavs]
    # Drop near-silent windows before embedding
    keep_idx = [i for i, rms in enumerate(window_quality) if rms >= min_rms]
    windows = [windows[i] for i in keep_idx]
    wavs = [wavs[i] for i in keep_idx]
    # Re-id windows densely for artifacts
    windows = [
        SpeechWindow(id=i, start_s=w.start_s, end_s=w.end_s) for i, w in enumerate(windows)
    ]
    timings["windows_s"] = time.perf_counter() - t

    voiced = [voiced_duration_s(wav, audio.sample_rate) for wav in wavs]
    # Off by default. The loudness floor is absolute, so a 0.30 s gate removed quiet
    # far-field students: labelled student speech found fell from 6.6 s to 2.0 s on
    # yt_rec_b, and dropping three windows of yt_rec_a produced a false speaker.
    cluster_idx = [i for i, duration in enumerate(voiced) if duration >= min_voiced_s]
    low_voiced = len(windows) - len(cluster_idx)
    cluster_windows = [windows[i] for i in cluster_idx]
    cluster_wavs = [wavs[i] for i in cluster_idx]

    t = time.perf_counter()
    if cluster_wavs:
        embeddings = embed_waveforms(
            cluster_wavs,
            sample_rate=audio.sample_rate,
            batch_size=max(1, int(ecapa_batch_size)),
            savedir=ecapa_savedir,
        )
    else:
        embeddings = np.zeros((0, 192), dtype=np.float32)
    timings["embed_s"] = time.perf_counter() - t

    t = time.perf_counter()
    durations = np.asarray([w.duration_s for w in cluster_windows], dtype=np.float64)
    starts = np.asarray([w.start_s for w in cluster_windows], dtype=np.float64)
    ends = np.asarray([w.end_s for w in cluster_windows], dtype=np.float64)
    if embeddings.size:
        clustering = cluster_embeddings(
            embeddings,
            speaker_count=speaker_count,
            oracle_k=oracle_k,
            k_max=k_max,
            max_cluster_windows=max_cluster_windows,
            window_durations_s=durations,
            window_starts_s=starts,
            window_ends_s=ends,
        )
    else:
        clustering = ClusteringResult(
            labels=np.zeros(0, dtype=np.int64),
            k=0,
            method="empty",
            silhouette=0.0,
            scores_by_k={},
            n_clustered=0,
            n_assigned=0,
        )
    timings["cluster_s"] = time.perf_counter() - t

    labels = np.full(len(windows), -1, dtype=np.int64)
    for local_i, global_i in enumerate(cluster_idx):
        if local_i < clustering.labels.size:
            labels[global_i] = int(clustering.labels[local_i])
    full_embeddings = np.zeros((len(windows), embeddings.shape[1] if embeddings.ndim == 2 and embeddings.size else 192), dtype=np.float32)
    for local_i, global_i in enumerate(cluster_idx):
        if local_i < embeddings.shape[0]:
            full_embeddings[global_i] = embeddings[local_i]

    mic_info: dict[str, Any] = {"applied": False}
    if teacher_mic is not None and np.any(labels >= 0):
        from classroom_analytics.pipeline.mic_activity import refine_labels_with_microphone

        refined, mic_info = refine_labels_with_microphone(
            full_embeddings,
            labels,
            windows,
            audio.waveform,
            teacher_mic.waveform,
            audio.sample_rate,
        )
        labels = np.asarray(refined, dtype=np.int64)
        if mic_info.get("applied"):
            clustering = ClusteringResult(
                labels=labels,
                k=len({int(v) for v in labels.tolist() if int(v) >= 0}),
                method=f"{clustering.method}+mic_activity",
                silhouette=clustering.silhouette,
                scores_by_k=clustering.scores_by_k,
                n_clustered=clustering.n_clustered,
                n_assigned=clustering.n_assigned,
            )
    if low_voiced:
        clustering = ClusteringResult(
            labels=labels,
            k=len({int(v) for v in labels.tolist() if int(v) >= 0}),
            method=f"{clustering.method}+voiced_gate",
            silhouette=clustering.silhouette,
            scores_by_k=clustering.scores_by_k,
            n_clustered=clustering.n_clustered,
            n_assigned=int(np.sum(labels >= 0)),
        )
    else:
        clustering = ClusteringResult(
            labels=labels,
            k=clustering.k,
            method=clustering.method,
            silhouette=clustering.silhouette,
            scores_by_k=clustering.scores_by_k,
            n_clustered=clustering.n_clustered,
            n_assigned=clustering.n_assigned,
        )
    embeddings = full_embeddings

    t = time.perf_counter()
    segments = build_timeline(
        windows,
        clustering.labels,
        duration_s=audio.duration_s,
        merge_gap_s=0.45,
    )
    timings["timeline_s"] = time.perf_counter() - t
    timings["total_s"] = sum(timings.values())

    art = P2Artifacts(
        recording_id=recording_id,
        out_dir=out_dir,
        windows=windows,
        clustering=clustering,
        segments=segments,
        timings_s=timings,
        speaker_count_mode=speaker_count,
        embeddings=embeddings,
    )
    kept_quality = [window_quality[i] for i in keep_idx] if window_quality else []
    _write_artifacts(
        art,
        audio,
        embeddings,
        mic_info=mic_info,
        embedding_quality={
            "windows_kept": len(windows),
            "windows_dropped_silent": len(window_quality) - len(keep_idx),
            "mean_window_rms": round(float(np.mean(kept_quality)), 5) if kept_quality else 0.0,
            "low_energy_windows": int(sum(1 for rms in kept_quality if rms < 0.01)),
            "low_voiced_windows": int(low_voiced),
            "clustered_windows": len(cluster_idx),
            "min_voiced_s": min_voiced_s,
        },
    )
    return art


def _cluster_quality(embeddings: np.ndarray, labels: np.ndarray) -> dict[str, Any]:
    from classroom_analytics.pipeline.clustering import l2_normalize

    labels = np.asarray(labels, dtype=np.int64)
    usable = labels >= 0
    if embeddings.size == 0 or not np.any(usable):
        return {"within_cluster": {}, "centroid_similarity": {}}
    x = l2_normalize(embeddings)
    within: dict[str, float] = {}
    cents: dict[int, np.ndarray] = {}
    for lab in sorted(set(int(v) for v in labels[usable].tolist())):
        members = x[labels == lab]
        if members.size == 0:
            continue
        center = l2_normalize(members.mean(axis=0, keepdims=True))[0]
        cents[lab] = center
        within[str(lab)] = round(float(np.mean(members @ center)), 4)
    similarity: dict[str, float] = {}
    labs = sorted(cents)
    for i, left in enumerate(labs):
        for right in labs[i + 1 :]:
            similarity[f"{left}-{right}"] = round(float(cents[left] @ cents[right]), 4)
    return {"within_cluster": within, "centroid_similarity": similarity}


def _speaker_count_uncertain(scores_by_k: dict[int, float], chosen_k: int) -> bool:
    if chosen_k < 1:
        return True
    current = float(scores_by_k.get(chosen_k, 0.0))
    nxt = float(scores_by_k.get(chosen_k + 1, -1.0))
    return nxt >= 0.0 and nxt >= current - 0.04


def _write_artifacts(
    art: P2Artifacts,
    audio: AudioData,
    embeddings: np.ndarray,
    mic_info: dict[str, Any] | None = None,
    embedding_quality: dict[str, Any] | None = None,
) -> None:
    totals = speaker_totals(art.segments)
    speakers_doc: dict[str, Any] = {
        "recording_id": art.recording_id,
        "speaker_count_mode": art.speaker_count_mode,
        "speaker_count_method": art.clustering.method,
        "k": art.clustering.k,
        "silhouette": art.clustering.silhouette,
        "scores_by_k": {str(k): v for k, v in art.clustering.scores_by_k.items()},
        "embedding_model": ECAPA_SOURCE,
        "num_windows": len(art.windows),
        "microphone_activity": mic_info or {"applied": False},
        "embedding_quality": embedding_quality or {},
        "cluster_quality": _cluster_quality(embeddings, art.clustering.labels),
        "speaker_count_uncertain": _speaker_count_uncertain(art.clustering.scores_by_k, art.clustering.k),
        "embedding_dim": int(embeddings.shape[1]) if embeddings.size else 0,
        "speakers": [
            {
                "speaker_id": spk,
                "total_speech_s": round(dur, 3),
            }
            for spk, dur in sorted(totals.items())
        ],
        "ablation_a1_note": (
            "Compare --speaker-count auto vs fixed2 for speaker-count ablation."
        ),
    }
    art.speakers_path.write_text(json.dumps(speakers_doc, indent=2), encoding="utf-8")

    timeline_doc = {
        "recording_id": art.recording_id,
        "duration_s": audio.duration_s,
        "segments": [s.to_dict() for s in art.segments],
    }
    art.timeline_path.write_text(json.dumps(timeline_doc, indent=2), encoding="utf-8")

    summary = {
        "phase": "P2",
        "recording_id": art.recording_id,
        "device": "cpu",
        "speaker_count_mode": art.speaker_count_mode,
        "k": art.clustering.k,
        "method": art.clustering.method,
        "num_windows": len(art.windows),
        "num_segments": len(art.segments),
        "n_clustered": art.clustering.n_clustered,
        "timings_s": art.timings_s,
        "artifacts": {
            "speakers": art.speakers_path.name,
            "timeline": art.timeline_path.name,
        },
    }
    art.summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
