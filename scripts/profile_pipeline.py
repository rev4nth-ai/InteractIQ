#!/usr/bin/env python3
"""Phase 8 component profiler — wall times + peak RSS for pipeline stages."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]


def peak_rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("audio", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "reports" / "phase8_performance_profile.json")
    p.add_argument("--md-out", type=Path, default=None, help="Optional markdown companion (default: phase8 path)")
    p.add_argument("--asr-mode", default="full_file", choices=["full_file", "per_segment"])
    p.add_argument("--speaker-count", default="auto")
    p.add_argument("--skip-asr", action="store_true")
    p.add_argument("--cpu-threads", type=int, default=None)
    p.add_argument("--preload", action="store_true", help="Eager-load ASR/ECAPA before timed stages")
    p.add_argument(
        "--asr-warmup",
        action="store_true",
        help="After preload, run one discarded full-file generate on the audio (separates cold vs warm)",
    )
    p.add_argument("--title", default="Phase 8 — Performance profile")
    args = p.parse_args()

    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.p1 import run_p1
    from classroom_analytics.pipeline.p2 import run_p2
    from classroom_analytics.pipeline.p3 import run_p3
    from classroom_analytics.pipeline.p4 import run_p4
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.runtime import configure_cpu_threads

    thr = configure_cpu_threads(args.cpu_threads)
    proc = psutil.Process()
    rss0 = peak_rss_mb()
    timings: dict[str, float] = {}
    meta: dict = {"threads": thr, "rss_start_mb": rss0, "preload": bool(args.preload)}

    if args.preload:
        t_pre = time.perf_counter()
        from classroom_analytics.pipeline.embeddings import load_ecapa

        load_ecapa()
        if not args.skip_asr:
            from classroom_analytics.pipeline.asr import load_asr

            load_asr("nano")
        meta["preload_s"] = time.perf_counter() - t_pre

    t0 = time.perf_counter()
    audio = load_wav(args.audio, force_resample=False)
    timings["load_s"] = time.perf_counter() - t0
    meta["duration_s"] = audio.duration_s

    if args.asr_warmup and not args.skip_asr:
        from classroom_analytics.pipeline.asr import transcribe_waveform

        t_w = time.perf_counter()
        _ = transcribe_waveform(audio.waveform, asr_model="nano", language="en")
        meta["asr_warmup_s"] = time.perf_counter() - t_w
        meta["asr_warmup"] = True

    out_dir = ROOT / "outputs" / "_profile_tmp"
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.skip_asr:
        t = time.perf_counter()
        vad = run_vad(audio.waveform, audio.sample_rate)
        timings["vad_s"] = time.perf_counter() - t
        timings["asr_s"] = 0.0
        words = None
        asr_model_id = None
        p1_rtf = None
    else:
        t = time.perf_counter()
        p1 = run_p1(
            args.audio,
            out_dir,
            recording_id="profile",
            asr_model="nano",
            language="en",
            asr_mode=args.asr_mode,
        )
        timings.update({f"p1_{k}": v for k, v in p1.timings_s.items()})
        timings["vad_s"] = p1.timings_s.get("vad_s", 0.0)
        timings["asr_s"] = p1.timings_s.get("asr_s", 0.0)
        timings["load_s"] = p1.timings_s.get("load_s", timings["load_s"])
        vad = p1.vad_segments
        words = list(p1.asr.words)
        asr_model_id = p1.asr.model_id
        p1_rtf = p1.realtime_factor
        audio = p1.audio

    t = time.perf_counter()
    p2 = run_p2(
        audio,
        vad,
        out_dir,
        recording_id="profile",
        speaker_count=args.speaker_count,
    )
    timings["p2_total_s"] = time.perf_counter() - t
    timings.update({f"p2_{k}": v for k, v in p2.timings_s.items()})

    t = time.perf_counter()
    p3 = run_p3(p2.segments, out_dir, recording_id="profile", words=words)
    timings["p3_s"] = time.perf_counter() - t

    t = time.perf_counter()
    run_p4(
        recording_id="profile",
        out_dir=out_dir,
        audio_basename=args.audio.name,
        duration_s=audio.duration_s,
        segments=p2.segments,
        role_decision=p3.decision,
        words=words,
        vad_segments=vad,
        asr_model_id=asr_model_id,
        speaker_count_method=p2.clustering.method,
        realtime_factor=p1_rtf,
    )
    timings["p4_s"] = time.perf_counter() - t

    wall = sum(
        v
        for k, v in timings.items()
        if k.endswith("_s") or k in {"load_s", "vad_s", "asr_s", "p2_total_s", "p3_s", "p4_s"}
    )
    # Prefer explicit stage sum without double-counting p1_* and load/vad/asr
    stage_wall = (
        timings.get("load_s", 0)
        + timings.get("vad_s", 0)
        + timings.get("asr_s", 0)
        + timings.get("p2_total_s", 0)
        + timings.get("p3_s", 0)
        + timings.get("p4_s", 0)
    )
    rtf = stage_wall / audio.duration_s if audio.duration_s else None
    rss1 = peak_rss_mb()

    report = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "audio": str(args.audio),
        "asr_mode": args.asr_mode,
        "skip_asr": args.skip_asr,
        "speaker_count": args.speaker_count,
        "duration_s": audio.duration_s,
        "timings_s": timings,
        "stage_wall_s": stage_wall,
        "pipeline_rtf": rtf,
        "p1_rtf": p1_rtf,
        "peak_rss_mb": rss1,
        "rss_delta_mb": rss1 - rss0,
        "k": p2.clustering.k,
        "method": p2.clustering.method,
        "vad_segments": len(vad),
        "meta": meta,
        "rtf_definition": "stage_wall_s / audio_duration_s (load+vad+asr+p2+p3+p4)",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md = args.md_out or (ROOT / "reports" / "phase8_performance_profile.md")
    # Never overwrite Phase 8 baseline markdown unless explicitly targeting it.
    if "phase8_performance_profile" in md.name and args.out.name.startswith("phase9"):
        md = ROOT / "reports" / "phase9_performance_profile.md"
    md.write_text(
        "\n".join(
            [
                f"# {args.title}",
                "",
                f"**Audio:** `{args.audio}` ({audio.duration_s:.1f}s)",
                f"**ASR mode:** {args.asr_mode} · skip_asr={args.skip_asr}",
                f"**CPU threads:** {thr.get('threads')} · preload={args.preload}",
                f"**Pipeline RTF:** {rtf:.3f}" if rtf else "**Pipeline RTF:** n/a",
                f"**Peak RSS:** {rss1:.0f} MB",
                "",
                "## Stage timings (s)",
                "",
                "| Stage | Seconds | Share |",
                "|-------|--------:|------:|",
            ]
            + [
                f"| {k} | {v:.2f} | {(100 * v / stage_wall) if stage_wall else 0:.1f}% |"
                for k, v in sorted(timings.items())
                if isinstance(v, (int, float))
            ]
            + [
                "",
                f"Raw JSON: `{args.out.as_posix()}`",
                "",
                "Phase 7/8 baseline profile files are preserved unchanged.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(json.dumps({"rtf": rtf, "stage_wall_s": stage_wall, "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
