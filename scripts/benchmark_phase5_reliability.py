#!/usr/bin/env python3
"""Full-pipeline reliability timing on opensource_2spk_30s (CPU). Writes phase5 raw JSON."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _rss_mb() -> float:
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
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

        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb
        )
        return float(pmc.PeakWorkingSetSize) / (1024 * 1024)
    except Exception:
        return -1.0


def main() -> int:
    wav = ROOT / "data" / "raw" / "opensource_2spk_30s.wav"
    if not wav.is_file():
        print(f"MISSING {wav}", file=sys.stderr)
        return 2

    ca = ROOT / ".venv" / "Scripts" / "classroom-analytics.exe"
    out = ROOT / "outputs" / "_phase5_reliability"
    rid = "phase5_2spk_30s"
    cmd = [
        str(ca),
        "analyze",
        str(wav),
        "-o",
        str(out),
        "--recording-id",
        rid,
        "--asr-model",
        "nano",
        "--language",
        "en",
        "--speaker-count",
        "fixed2",
        "--device",
        "cpu",
    ]
    print("Running:", " ".join(cmd), flush=True)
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

    run_dir = out / rid
    result = {}
    p1 = {}
    p2 = {}
    if (run_dir / "result.json").is_file():
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    if (run_dir / "p1_summary.json").is_file():
        p1 = json.loads((run_dir / "p1_summary.json").read_text(encoding="utf-8"))
    if (run_dir / "p2_summary.json").is_file():
        p2 = json.loads((run_dir / "p2_summary.json").read_text(encoding="utf-8"))

    duration = float(result.get("meta", {}).get("duration_s") or p1.get("duration_s") or 30.0)
    consistency = {}
    if result:
        md = (run_dir / "report.md").read_text(encoding="utf-8") if (run_dir / "report.md").is_file() else ""
        metrics = result.get("metrics") or {}
        consistency = {
            "speakers_in_json": len(result.get("speakers") or []),
            "questions_json": len(result.get("questions") or []),
            "words_json": len(result.get("words") or []),
            "unknown_words": sum(
                1 for w in (result.get("words") or []) if w.get("speaker_id") == "UNKNOWN"
            ),
            "unknown_roles_preserved": sum(
                1
                for w in (result.get("words") or [])
                if w.get("speaker_id") == "UNKNOWN" and w.get("role") == "unknown"
            ),
            "timestamps_within_duration": all(
                0.0 <= float(w.get("start_s", 0)) <= duration + 0.5
                and float(w.get("end_s", 0)) <= duration + 0.5
                for w in (result.get("words") or [])
            ),
            "md_mentions_teacher": "Teacher" in md or "teacher" in md.lower(),
            "metrics_keys": sorted(metrics.keys()),
        }

    raw = {
        "fixture": wav.name,
        "exit_code": proc.returncode,
        "cuda_available": False,
        "device": "cpu",
        "wall_clock_s": wall,
        "audio_duration_s": duration,
        "full_pipeline_rtf": wall / duration if duration else None,
        "p1_realtime_factor": p1.get("realtime_factor"),
        "p1_timings_s": p1.get("timings_s"),
        "p2_timings_s": p2.get("timings_s"),
        "result_meta_pipeline_rtf": (result.get("meta") or {}).get("pipeline_realtime_factor"),
        "result_meta_realtime_factor_p1": (result.get("meta") or {}).get("realtime_factor"),
        "peak_rss_parent_mb": _rss_mb(),
        "consistency": consistency,
        "stderr_tail": (proc.stderr or "")[-800:],
        "stdout_tail": (proc.stdout or "")[-800:],
    }
    dest = ROOT / "reports" / "phase5_reliability_raw.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    print(json.dumps({k: raw[k] for k in (
        "exit_code", "wall_clock_s", "full_pipeline_rtf", "p1_realtime_factor",
        "result_meta_pipeline_rtf", "consistency"
    )}, indent=2), flush=True)
    print(f"Wrote {dest}", flush=True)
    return 0 if proc.returncode == 0 else proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
