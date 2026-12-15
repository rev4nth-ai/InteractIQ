#!/usr/bin/env python3
"""Phase 12.1 — P2-focused profiler (mentor: profile P2 first).

Measures windows / ECAPA load / embed / cluster / timeline separately.
Reports cold vs warm ECAPA. Does not change pipeline defaults.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]


def peak_rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 12 P2 profiler")
    ap.add_argument(
        "audio",
        type=Path,
        nargs="?",
        default=ROOT / "data" / "raw" / "opensource_2spk_30s.wav",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "reports" / "phase12" / "performance" / "p2_profile_30s.json",
    )
    ap.add_argument("--window-s", type=float, default=1.5)
    ap.add_argument("--hop-s", type=float, default=0.75)
    ap.add_argument("--cpu-threads", type=int, default=None)
    ap.add_argument("--batch-size", type=int, default=16)
    args = ap.parse_args()

    import sys

    sys.path.insert(0, str(ROOT / "src"))

    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.clustering import cluster_embeddings
    from classroom_analytics.pipeline.embeddings import ECAPA_SOURCE, embed_waveforms, load_ecapa
    from classroom_analytics.pipeline.timeline import build_timeline
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.pipeline.windows import (
        SpeechWindow,
        extract_window_waveforms,
        make_windows,
        window_rms,
    )
    from classroom_analytics.runtime import configure_cpu_threads
    from classroom_analytics.pipeline.embeddings import reset_ecapa_cache

    thr = configure_cpu_threads(args.cpu_threads)
    report: dict = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "phase": "12.1",
        "focus": "P2_only",
        "audio": str(args.audio.resolve()),
        "hardware": {
            "cpu": platform.processor() or platform.machine(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "ram_gb_total": round(psutil.virtual_memory().total / (1024**3), 2),
        },
        "config": {
            "threads": thr,
            "window_s": args.window_s,
            "hop_s": args.hop_s,
            "batch_size": args.batch_size,
            "ecapa": ECAPA_SOURCE,
            "min_rms": 1e-4,
        },
        "stages": {},
        "notes": [],
    }

    rss0 = peak_rss_mb()
    t0 = time.perf_counter()
    audio = load_wav(args.audio, force_resample=False)
    report["stages"]["load_wav_s"] = round(time.perf_counter() - t0, 4)
    report["duration_s"] = round(audio.duration_s, 3)

    t0 = time.perf_counter()
    vad_segments = run_vad(audio.waveform, sample_rate=audio.sample_rate)
    report["stages"]["vad_s"] = round(time.perf_counter() - t0, 4)
    report["num_vad_segments"] = len(vad_segments)
    speech_s = sum(s.end_s - s.start_s for s in vad_segments)
    report["speech_s"] = round(speech_s, 3)

    # --- Cold ECAPA path (force unload cache) ---
    reset_ecapa_cache()
    t0 = time.perf_counter()
    load_ecapa()
    cold_load = time.perf_counter() - t0
    report["stages"]["ecapa_cold_load_s"] = round(cold_load, 4)

    t0 = time.perf_counter()
    windows = make_windows(
        vad_segments,
        window_s=args.window_s,
        hop_s=args.hop_s,
        min_window_s=0.5,
    )
    wavs = extract_window_waveforms(audio.waveform, audio.sample_rate, windows)
    keep = [i for i, w in enumerate(wavs) if window_rms(w) >= 1e-4]
    windows = [windows[i] for i in keep]
    wavs = [wavs[i] for i in keep]
    windows = [SpeechWindow(id=i, start_s=w.start_s, end_s=w.end_s) for i, w in enumerate(windows)]
    win_s = time.perf_counter() - t0
    report["stages"]["windows_extract_s"] = round(win_s, 4)
    report["num_windows"] = len(windows)

    t0 = time.perf_counter()
    embeddings = embed_waveforms(
        wavs,
        sample_rate=audio.sample_rate,
        batch_size=args.batch_size,
    )
    cold_embed = time.perf_counter() - t0
    report["stages"]["embed_cold_s"] = round(cold_embed, 4)
    report["embedding_shape"] = list(embeddings.shape)

    # --- Warm ECAPA embed (same windows, cached model) ---
    t0 = time.perf_counter()
    embeddings_w = embed_waveforms(
        wavs,
        sample_rate=audio.sample_rate,
        batch_size=args.batch_size,
    )
    warm_embed = time.perf_counter() - t0
    report["stages"]["embed_warm_s"] = round(warm_embed, 4)
    report["embed_warmup_l2_delta_max"] = float(
        np.max(np.abs(embeddings - embeddings_w)) if embeddings.size else 0.0
    )

    durations = np.asarray([w.duration_s for w in windows], dtype=np.float64)
    starts = np.asarray([w.start_s for w in windows], dtype=np.float64)
    ends = np.asarray([w.end_s for w in windows], dtype=np.float64)

    t0 = time.perf_counter()
    clustering = cluster_embeddings(
        embeddings_w,
        speaker_count="auto",
        k_max=12,
        max_cluster_windows=300,
        window_durations_s=durations,
        window_starts_s=starts,
        window_ends_s=ends,
    )
    cluster_s = time.perf_counter() - t0
    report["stages"]["cluster_s"] = round(cluster_s, 4)
    report["num_speakers_pred"] = int(clustering.k)
    report["cluster_method"] = clustering.method

    t0 = time.perf_counter()
    segments = build_timeline(
        windows,
        clustering.labels,
        duration_s=audio.duration_s,
        merge_gap_s=0.45,
    )
    report["stages"]["timeline_s"] = round(time.perf_counter() - t0, 4)
    report["num_timeline_segments"] = len(segments)

    # Aggregate P2 walls
    p2_warm = (
        report["stages"]["windows_extract_s"]
        + report["stages"]["embed_warm_s"]
        + report["stages"]["cluster_s"]
        + report["stages"]["timeline_s"]
    )
    p2_cold = (
        report["stages"]["ecapa_cold_load_s"]
        + report["stages"]["windows_extract_s"]
        + report["stages"]["embed_cold_s"]
        + report["stages"]["cluster_s"]
        + report["stages"]["timeline_s"]
    )
    report["p2_warm_wall_s"] = round(p2_warm, 4)
    report["p2_cold_wall_s"] = round(p2_cold, 4)
    report["p2_warm_rtf"] = round(p2_warm / max(audio.duration_s, 1e-9), 4)
    report["p2_cold_rtf"] = round(p2_cold / max(audio.duration_s, 1e-9), 4)
    report["rss_start_mb"] = round(rss0, 1)
    report["rss_end_mb"] = round(peak_rss_mb(), 1)

    # Mentor hypothesis checks
    if report["stages"]["cluster_s"] < 1.0:
        report["notes"].append(
            "Clustering wall << 1s on this fixture — not the dominant P2 cost."
        )
    if report["stages"]["embed_warm_s"] > report["stages"]["cluster_s"] * 10:
        report["notes"].append(
            "Warm ECAPA embed dominates P2 on this fixture (vs clustering)."
        )
    report["notes"].append(
        "ECAPA uses process-level cache (embeddings._classifier); not reloaded per window."
    )
    report["notes"].append(
        "This profile excludes ASR; full-pipeline RTF remains ASR-dominated per Phase 11."
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = args.out.with_suffix(".md")
    lines = [
        "# Phase 12.1 — P2 profile",
        "",
        f"- Audio: `{args.audio.name}` ({report['duration_s']} s)",
        f"- Windows: {report['num_windows']} @ {args.window_s}/{args.hop_s} s",
        f"- Threads: {thr}",
        "",
        "| Stage | Seconds |",
        "|-------|--------:|",
    ]
    for k, v in report["stages"].items():
        lines.append(f"| `{k}` | {v} |")
    lines += [
        "",
        f"**P2 warm wall:** {report['p2_warm_wall_s']} s · **RTF:** {report['p2_warm_rtf']}",
        f"**P2 cold wall:** {report['p2_cold_wall_s']} s · **RTF:** {report['p2_cold_rtf']}",
        f"**Predicted speakers:** {report['num_speakers_pred']}",
        f"**RSS end:** {report['rss_end_mb']} MB",
        "",
        "## Notes",
        "",
    ]
    for n in report["notes"]:
        lines.append(f"- {n}")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps({k: report[k] for k in ("p2_warm_wall_s", "p2_warm_rtf", "p2_cold_wall_s", "p2_cold_rtf", "num_windows", "stages")}, indent=2))
    print("wrote", args.out)
    print("wrote", md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
