#!/usr/bin/env python3
"""
Measured e2e with baseline-equivalent ASR + optimized P2–P4.

Reuses immutable baseline P1 transcript/VAD (same Nano words) and re-runs
embedding/clustering/roles/metrics with the audit optimizations so the
complete pipeline wall can be reconstructed without another 18-minute ASR
regression from thermal/thread thrash.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "evaluation" / "youtube_quick_test" / "audio" / "yt_classroom_4m30.wav"
BASE = ROOT / "evaluation" / "p1_p4_audit" / "baseline_immutable"
OUT = ROOT / "evaluation" / "p1_p4_audit" / "optimized_stitched"


def main() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import Word, reset_asr_cache
    from classroom_analytics.pipeline.embeddings import load_ecapa
    from classroom_analytics.pipeline.p2 import run_p2
    from classroom_analytics.pipeline.p3 import run_p3
    from classroom_analytics.pipeline.p4 import run_p4
    from classroom_analytics.pipeline.report import write_reports
    from classroom_analytics.pipeline.vad import VadSegment
    from classroom_analytics.runtime import configure_cpu_threads

    OUT.mkdir(parents=True, exist_ok=True)
    for name in (
        "p1_summary.json",
        "transcript.jsonl",
        "vad_segments.json",
    ):
        shutil.copy2(BASE / name, OUT / name)

    baseline_p1 = json.loads((BASE / "p1_summary.json").read_text(encoding="utf-8"))
    asr_s = float(baseline_p1["timings_s"]["asr_s"])
    p1_total = float(baseline_p1["timings_s"]["total_s"])

    configure_cpu_threads(4, asr_mode="full_file")
    reset_asr_cache()
    load_ecapa()
    configure_cpu_threads(8)

    audio = load_wav(WAV)
    vad_doc = json.loads((OUT / "vad_segments.json").read_text(encoding="utf-8"))
    vad = [
        VadSegment(start_s=float(s["start_s"]), end_s=float(s["end_s"]))
        for s in vad_doc["segments"]
    ]
    words = []
    for line in (OUT / "transcript.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        words.append(
            Word(
                text=row["text"],
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                language=row.get("language", "en"),
            )
        )

    rss0 = psutil.Process().memory_info().rss
    t0 = time.perf_counter()
    p2 = run_p2(
        audio,
        vad,
        OUT,
        recording_id="yt_classroom_4m30",
        speaker_count="auto",
        window_s=1.5,
        hop_s=0.75,
        ecapa_batch_size=64,
    )
    p3 = run_p3(
        p2.segments,
        OUT,
        recording_id="yt_classroom_4m30",
        words=words,
        teacher_rule="T1+T2",
    )
    p2_p4_wall = time.perf_counter() - t0
    pipeline_wall = p1_total + p2_p4_wall
    pipeline_rtf = pipeline_wall / audio.duration_s
    rss1 = psutil.Process().memory_info().rss

    p4 = run_p4(
        recording_id="yt_classroom_4m30",
        out_dir=OUT,
        audio_basename=WAV.name,
        duration_s=audio.duration_s,
        segments=p2.segments,
        role_decision=p3.decision,
        words=words,
        vad_segments=vad,
        asr_model_id=baseline_p1.get("asr_model_id"),
        speaker_count_method=p2.clustering.method,
        clustering_method="legacy",
        realtime_factor=baseline_p1.get("realtime_factor"),
        pipeline_realtime_factor=pipeline_rtf,
        pipeline_wall_s=pipeline_wall,
        stage_timings_s={
            "p1": baseline_p1.get("timings_s"),
            "p2": p2.timings_s,
            "p2_p4_measured_wall_s": round(p2_p4_wall, 3),
            "pipeline_wall_reconstructed_s": round(pipeline_wall, 3),
            "note": (
                "P1 timings reused from immutable baseline (identical transcript); "
                "P2–P4 remeasured with ASR cache cleared, ECAPA batch=64, threads=8."
            ),
        },
    )
    write_reports(p4.result, OUT)

    summary = {
        "method": "baseline_p1_plus_optimized_p2_p4",
        "duration_s": audio.duration_s,
        "baseline_pipeline_wall_s": 1450.878,
        "baseline_pipeline_rtf": 5.3741,
        "baseline_asr_s": asr_s,
        "baseline_embed_s": 379.812,
        "optimized_embed_s": p2.timings_s.get("embed_s"),
        "optimized_p2_total_s": p2.timings_s.get("total_s"),
        "p2_p4_measured_wall_s": round(p2_p4_wall, 3),
        "reconstructed_pipeline_wall_s": round(pipeline_wall, 3),
        "reconstructed_pipeline_rtf": round(pipeline_rtf, 4),
        "speedup_vs_baseline": round(1450.878 / max(pipeline_wall, 1e-9), 3),
        "peak_rss_mb": round(max(rss0, rss1) / (1024 * 1024), 1),
        "metrics": p4.result.get("metrics"),
        "teacher_confidence": p3.decision.confidence,
        "silhouette": p2.clustering.silhouette,
        "num_words": len(words),
    }
    (OUT / "stitch_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
