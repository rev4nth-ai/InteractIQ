#!/usr/bin/env python3
"""
Compare full_file vs experimental VAD-gated (per_segment) ASR on open fixtures.

Does not change default pipeline behavior. Writes:
  reports/vad_gated_asr_raw.json

Usage:
  python -u scripts/benchmark_vad_gated_asr.py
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

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")


def _log(msg: str) -> None:
    print(msg, flush=True)


def _timestamp_ok(words: list, duration_s: float) -> dict:
    if not words:
        return {"ok": True, "issues": [], "n": 0}
    issues: list[str] = []
    prev_end = -1.0
    for i, w in enumerate(words):
        if w.start_s < -0.05:
            issues.append(f"word[{i}] start<0 ({w.start_s})")
        if w.end_s < w.start_s - 1e-3:
            issues.append(f"word[{i}] end<start")
        if w.start_s > duration_s + 0.25:
            issues.append(f"word[{i}] start>{duration_s}")
        if i > 0 and w.start_s + 1e-3 < words[i - 1].start_s:
            issues.append(f"word[{i}] not chronological")
        prev_end = max(prev_end, w.end_s)
    return {"ok": len(issues) == 0, "issues": issues[:20], "n": len(words)}


def main() -> int:
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline import asr as asr_mod
    from classroom_analytics.pipeline.asr import (
        load_asr,
        pad_speech_intervals,
        transcribe_segments,
        transcribe_waveform,
    )
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.runtime import configure_cpu_threads

    thr = configure_cpu_threads()
    fixtures = [
        ROOT / "data" / "raw" / "opensource_2spk_30s.wav",
        ROOT / "data" / "raw" / "opensource_2spk_60s.wav",
        ROOT / "data" / "raw" / "opensource_3spk_40s.wav",
    ]
    for f in fixtures:
        if not f.is_file():
            print(f"MISSING {f}", file=sys.stderr)
            return 2

    asr_mod._processor = None
    asr_mod._model = None
    asr_mod._loaded_model_id = None

    results: dict = {
        "hardware": {
            "torch_threads": thr,
            "cuda": bool(__import__("torch").cuda.is_available()),
        },
        "pad_s": 0.15,
        "asr_runs_per_mode": 2,
        "model_load_s": None,
        "fixtures": [],
        "full_pipeline_cli": [],
    }

    _log("=== load_asr(nano) ===")
    t0 = time.perf_counter()
    load_asr("nano")
    results["model_load_s"] = time.perf_counter() - t0
    _log(f"load_asr: {results['model_load_s']:.3f}s")

    pad_s = 0.15
    for path in fixtures:
        audio = load_wav(path)
        dur = audio.duration_s
        _log(f"\n=== {path.name} ({dur:.2f}s) ===")
        vad = run_vad(audio.waveform, audio.sample_rate)
        speech_s = sum(s.duration_s for s in vad)
        intervals = pad_speech_intervals(
            [(s.start_s, s.end_s) for s in vad],
            pad_s=pad_s,
            duration_s=dur,
        )
        gated_audio_s = sum(b - a for a, b in intervals)
        row: dict = {
            "file": path.name,
            "duration_s": dur,
            "num_vad_segments": len(vad),
            "speech_s": speech_s,
            "speech_ratio": speech_s / dur if dur else None,
            "gated_intervals": len(intervals),
            "gated_audio_s": gated_audio_s,
            "full_file": {"runs": []},
            "per_segment": {"runs": []},
        }

        for mode in ("full_file", "per_segment"):
            for i in range(2):
                t1 = time.perf_counter()
                if mode == "full_file":
                    out = transcribe_waveform(
                        audio.waveform, asr_model="nano", language="en"
                    )
                else:
                    out = transcribe_segments(
                        audio.waveform,
                        audio.sample_rate,
                        [(s.start_s, s.end_s) for s in vad],
                        asr_model="nano",
                        language="en",
                        pad_s=pad_s,
                    )
                wall = time.perf_counter() - t1
                rtf = wall / dur if dur else None
                ts = _timestamp_ok(out.words, dur)
                run = {
                    "run": i + 1,
                    "label": "warm_1" if i == 0 else "warm_2",
                    "asr_wall_s": wall,
                    "asr_rtf": rtf,
                    "num_words": len(out.words),
                    "full_text_preview": (out.full_text or "")[:400],
                    "timestamp_check": ts,
                }
                row[mode]["runs"].append(run)
                _log(
                    f"  {mode} run{i+1}: {wall:.2f}s RTF={rtf:.3f} "
                    f"words={len(out.words)} ts_ok={ts['ok']}"
                )
            walls = [r["asr_wall_s"] for r in row[mode]["runs"]]
            row[mode]["asr_wall_mean_s"] = sum(walls) / len(walls)
            row[mode]["asr_rtf_mean"] = row[mode]["asr_wall_mean_s"] / dur
            row[mode]["num_words_last"] = row[mode]["runs"][-1]["num_words"]
            row[mode]["preview_last"] = row[mode]["runs"][-1]["full_text_preview"]

        ff = row["full_file"]["asr_wall_mean_s"]
        ps = row["per_segment"]["asr_wall_mean_s"]
        row["asr_speedup_vs_full"] = (ff / ps) if ps > 0 else None
        results["fixtures"].append(row)

        out_json = ROOT / "reports" / "vad_gated_asr_raw.json"
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    # Full pipeline CLI once per mode per fixture (cold process each time)
    ca = ROOT / ".venv" / "Scripts" / "classroom-analytics.exe"
    if ca.is_file():
        for path in fixtures:
            for mode in ("full_file", "per_segment"):
                rid = f"vadcmp_{mode}_{path.stem}"
                out_dir = ROOT / "outputs" / "_vad_gated_bench"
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
                    "--asr-mode",
                    mode,
                    "--vad-pad-s",
                    "0.15",
                ]
                _log(f"\n=== CLI {mode}: {path.name} ===")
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
                p1_path = out_dir / rid / "p1_summary.json"
                p1 = {}
                if p1_path.is_file():
                    p1 = json.loads(p1_path.read_text(encoding="utf-8"))
                entry = {
                    "file": path.name,
                    "asr_mode": mode,
                    "full_wall_s": wall,
                    "full_rtf": wall / audio.duration_s,
                    "exit_code": proc.returncode,
                    "p1_realtime_factor": p1.get("realtime_factor"),
                    "p1_timings_s": p1.get("timings_s"),
                    "num_vad_segments": p1.get("num_vad_segments"),
                    "num_words": p1.get("num_words"),
                    "speech_s": p1.get("speech_s"),
                    "full_text_preview": p1.get("full_text_preview"),
                }
                results["full_pipeline_cli"].append(entry)
                _log(
                    f"  wall={wall:.2f}s RTF={entry['full_rtf']:.3f} "
                    f"exit={proc.returncode} p1_rtf={p1.get('realtime_factor')} "
                    f"words={p1.get('num_words')}"
                )
                if proc.returncode != 0:
                    _log((proc.stderr or "")[-800:])
                out_json = ROOT / "reports" / "vad_gated_asr_raw.json"
                out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    else:
        _log("classroom-analytics.exe missing; skip CLI full-pipeline timing")

    out_json = ROOT / "reports" / "vad_gated_asr_raw.json"
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    _log(f"\nWrote {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
