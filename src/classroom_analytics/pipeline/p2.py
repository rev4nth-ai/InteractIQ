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
    # Drop near-silent windows before embedding
    keep_idx = [i for i, w in enumerate(wavs) if window_rms(w) >= min_rms]
    windows = [windows[i] for i in keep_idx]
    wavs = [wavs[i] for i in keep_idx]
    # Re-id windows densely for artifacts
    windows = [
        SpeechWindow(id=i, start_s=w.start_s, end_s=w.end_s) for i, w in enumerate(windows)
    ]
    timings["windows_s"] = time.perf_counter() - t

    t = time.perf_counter()
    embeddings = embed_waveforms(
        wavs,
        sample_rate=audio.sample_rate,
        batch_size=max(1, int(ecapa_batch_size)),
        savedir=ecapa_savedir,
    )
    timings["embed_s"] = time.perf_counter() - t

    t = time.perf_counter()
    durations = np.asarray([w.duration_s for w in windows], dtype=np.float64)
    starts = np.asarray([w.start_s for w in windows], dtype=np.float64)
    ends = np.asarray([w.end_s for w in windows], dtype=np.float64)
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
    timings["cluster_s"] = time.perf_counter() - t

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
    _write_artifacts(art, audio, embeddings)
    return art


def _write_artifacts(
    art: P2Artifacts,
    audio: AudioData,
    embeddings: np.ndarray,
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
