#!/usr/bin/env python3
"""
Standalone CPU performance investigation (does NOT modify pipeline source).

Measures:
  - model load time
  - ASR-only cold/warm inference (2 runs: first-after-load + warm)
  - stage breakdown (VAD, embed, cluster)
  - full-pipeline wall time via CLI subprocess
  - peak RSS (Windows WorkingSet)

Usage (from repo root, venv active):
  python -u scripts/benchmark_performance.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# Avoid Windows cp1252 crashes on HF/Cohere Unicode progress text
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")

import numpy as np  # noqa: E402


def _rss_mb() -> float:
    """Current process RSS in MiB (Windows-friendly)."""
    try:
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ctypes.windll.psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(pmc), pmc.cb
        )
        return float(pmc.WorkingSetSize) / (1024 * 1024)
    except Exception:
        return -1.0


def _peak_rss_mb() -> float:
    try:
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ctypes.windll.psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(pmc), pmc.cb
        )
        return float(pmc.PeakWorkingSetSize) / (1024 * 1024)
    except Exception:
        return -1.0


def _log(msg: str) -> None:
    print(msg, flush=True)


def main() -> int:
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline import asr as asr_mod
    from classroom_analytics.pipeline.asr import load_asr, transcribe_waveform
    from classroom_analytics.pipeline.clustering import cluster_embeddings
    from classroom_analytics.pipeline.embeddings import embed_waveforms
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.pipeline.windows import (
        extract_window_waveforms,
        make_windows,
        window_rms,
    )
    from classroom_analytics.runtime import configure_cpu_threads

    thr = configure_cpu_threads()
    all_fixtures = [
        ROOT / "data" / "raw" / "opensource_2spk_30s.wav",
        ROOT / "data" / "raw" / "opensource_2spk_60s.wav",
        ROOT / "data" / "raw" / "opensource_3spk_40s.wav",
    ]
    only = os.environ.get("BENCH_ONLY", "").strip()
    if only:
        wanted = {x.strip() for x in only.split(",") if x.strip()}
        fixtures = [f for f in all_fixtures if f.name in wanted or f.stem in wanted]
    else:
        fixtures = list(all_fixtures)
    skip_cli = os.environ.get("BENCH_SKIP_CLI", "").strip() in {"1", "true", "yes"}
    asr_runs = int(os.environ.get("BENCH_ASR_RUNS", "2"))
    for f in fixtures:
        if not f.is_file():
            print(f"MISSING fixture: {f}", file=sys.stderr)
            return 2

    # Reset in-process ASR cache so first load_asr is timed cleanly
    asr_mod._processor = None
    asr_mod._model = None
    asr_mod._loaded_model_id = None

    results: dict = {
        "hardware": {
            "note": "filled by runner host; see report",
            "torch_threads": thr,
            "cuda_available": bool(__import__("torch").cuda.is_available()),
            "device_forced": "cpu",
        },
        "model": {
            "id": "CohereLabs/cohere-transcribe-2.0-nano",
            "asr_size": "nano",
        },
        "rss_before_mb": _rss_mb(),
        "asr_path_notes": {
            "load_inside_transcribe": True,
            "path": (
                "transcribe_waveform -> load_asr (cached) -> "
                "processor.apply_transcription_request(full waveform) -> "
                "model.generate(..., return_alignment_logits=True) -> "
                "decode + align_word_timestamps"
            ),
            "rtf_includes_load_on_first_call": True,
            "chunking": "delegated to Cohere processor (auto-split long audio ~35s)",
            "batch_size": "1 (single waveform / request)",
        },
        "model_load": {},
        "fixtures": [],
        "full_pipeline_cli": [],
    }

    _log("=== Model load (disk cache -> RAM), CPU ===")
    t0 = time.perf_counter()
    load_asr("nano")
    load_s = time.perf_counter() - t0
    results["model_load"] = {
        "seconds": load_s,
        "rss_after_mb": _rss_mb(),
        "peak_rss_mb": _peak_rss_mb(),
        "cuda": bool(__import__("torch").cuda.is_available()),
    }
    _log(
        f"load_asr: {load_s:.3f}s  rss={_rss_mb():.1f} MiB "
        f"peak={_peak_rss_mb():.1f} MiB"
    )

    for path in fixtures:
        audio = load_wav(path)
        dur = audio.duration_s
        row: dict = {
            "file": path.name,
            "duration_s": dur,
            "samples": int(audio.waveform.shape[0]),
            "waveform_bytes": int(audio.waveform.nbytes),
            "asr_runs": [],
            "stages": {},
        }
        _log(f"\n=== Fixture {path.name} ({dur:.2f}s) ===")

        for i in range(asr_runs):
            t1 = time.perf_counter()
            out = transcribe_waveform(
                audio.waveform, asr_model="nano", language="en"
            )
            inf_s = time.perf_counter() - t1
            rtf = inf_s / dur if dur > 0 else None
            run = {
                "run": i + 1,
                "label": "post-load-1" if i == 0 else f"warm-{i}",
                "asr_wall_s": inf_s,
                "asr_rtf": rtf,
                "num_words": len(out.words),
                "rss_mb": _rss_mb(),
                "peak_rss_mb": _peak_rss_mb(),
            }
            row["asr_runs"].append(run)
            _log(
                f"  ASR run{i+1}: {inf_s:.3f}s  RTF={rtf:.3f}  "
                f"words={len(out.words)}  rss={_rss_mb():.1f} MiB"
            )

        t = time.perf_counter()
        vad = run_vad(audio.waveform, audio.sample_rate)
        row["stages"]["vad_s"] = time.perf_counter() - t

        t = time.perf_counter()
        wins = make_windows(vad)
        wavs = extract_window_waveforms(audio.waveform, audio.sample_rate, wins)
        keep = [i for i, w in enumerate(wavs) if window_rms(w) >= 1e-4]
        wins = [wins[i] for i in keep]
        wavs = [wavs[i] for i in keep]
        emb = embed_waveforms(wavs, sample_rate=audio.sample_rate)
        row["stages"]["embed_s"] = time.perf_counter() - t
        row["stages"]["num_windows"] = len(wins)

        t = time.perf_counter()
        cl = cluster_embeddings(emb, speaker_count="fixed2")
        row["stages"]["cluster_s"] = time.perf_counter() - t
        row["stages"]["k"] = cl.k
        _log(
            f"  stages: vad={row['stages']['vad_s']:.3f}s "
            f"embed={row['stages']['embed_s']:.3f}s "
            f"cluster={row['stages']['cluster_s']:.3f}s k={cl.k}"
        )

        warm_rtfs = [r["asr_rtf"] for r in row["asr_runs"][1:] if r["asr_rtf"]]
        row["asr_rtf_first_after_load"] = row["asr_runs"][0]["asr_rtf"]
        row["asr_rtf_warm_mean"] = float(np.mean(warm_rtfs)) if warm_rtfs else None
        results["fixtures"].append(row)

        # Checkpoint after each fixture so a crash still leaves partial JSON
        out_json = ROOT / "reports" / "performance_raw.json"
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    ca = ROOT / ".venv" / "Scripts" / "classroom-analytics.exe"
    if skip_cli:
        _log("\n=== Skipping full-pipeline CLI (BENCH_SKIP_CLI) ===")
    elif not ca.is_file():
        print(
            "classroom-analytics.exe missing; skip full-pipeline CLI runs",
            file=sys.stderr,
        )
    else:
        for path in fixtures:
            rid = f"bench_{path.stem}"
            out_dir = ROOT / "outputs" / "_bench"
            cmd = [
                str(ca),
                "analyze",
                str(path),
                "-o",
                str(out_dir),
                "--recording-id",
                rid,
                "--asr-model",
                "nano",
                "--language",
                "en",
                "--speaker-count",
                "fixed2",
            ]
            _log(f"\n=== Full pipeline CLI: {path.name} ===")
            t0 = time.perf_counter()
            proc = subprocess.run(
                cmd,
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
            )
            wall = time.perf_counter() - t0
            audio = load_wav(path)
            rtf = wall / audio.duration_s
            summary_path = out_dir / rid / "p1_summary.json"
            p1 = {}
            if summary_path.is_file():
                p1 = json.loads(summary_path.read_text(encoding="utf-8"))
            entry = {
                "file": path.name,
                "duration_s": audio.duration_s,
                "full_wall_s": wall,
                "full_rtf": rtf,
                "exit_code": proc.returncode,
                "p1_realtime_factor": p1.get("realtime_factor"),
                "p1_timings_s": p1.get("timings_s"),
                "stderr_tail": (proc.stderr or "")[-500:],
            }
            results["full_pipeline_cli"].append(entry)
            _log(
                f"  full wall={wall:.2f}s RTF={rtf:.3f} exit={proc.returncode} "
                f"p1_rtf={p1.get('realtime_factor')}"
            )
            if proc.returncode != 0:
                _log((proc.stderr or "")[-1000:])

            out_json = ROOT / "reports" / "performance_raw.json"
            out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    results["rss_final_mb"] = _rss_mb()
    results["peak_rss_mb"] = _peak_rss_mb()

    out_json = ROOT / "reports" / "performance_raw.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    _log(f"\nWrote {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
