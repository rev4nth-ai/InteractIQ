#!/usr/bin/env python3
"""Real classroom OER benchmark: ASR assist, timed analyze wrappers, eval."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "evaluation" / "real_classroom_benchmark"
AUDIO = BENCH / "audio"
OUT_ROOT = BENCH / "per_recording"
ANN = BENCH / "manual_annotations"


def rss_gb() -> float:
    return psutil.Process().memory_info().rss / (1024**3)


def peak_rss_gb() -> float:
    p = psutil.Process()
    try:
        return p.memory_info().peak_wset / (1024**3)
    except Exception:
        return rss_gb()


def asr_assist(wav: Path, out_jsonl: Path) -> dict:
    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import load_asr, warmup_asr, transcribe_waveform
    from classroom_analytics.runtime import configure_cpu_threads

    configure_cpu_threads(4)
    audio = load_wav(wav)
    load_asr("nano")
    warmup_asr("nano")
    t0 = time.perf_counter()
    asr = transcribe_waveform(audio.waveform, asr_model="nano", language="en")
    wall = time.perf_counter() - t0
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with out_jsonl.open("w", encoding="utf-8") as f:
        for w in asr.words:
            f.write(json.dumps(w.to_dict(), ensure_ascii=False) + "\n")
    (out_jsonl.with_suffix(".txt")).write_text(asr.full_text or "", encoding="utf-8")
    return {
        "words": len(asr.words),
        "wall_s": round(wall, 3),
        "duration_s": audio.duration_s,
        "rtf": round(wall / audio.duration_s, 4),
        "full_text_preview": (asr.full_text or "")[:500],
    }


def run_analyze(wav: Path, out_dir: Path, *, recording_id: str, extra: list[str] | None = None) -> dict:
    """Cold/warm timed CLI analyze with peak RAM sampling via child process wrapper."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(ROOT / ".venv" / "Scripts" / "classroom-analytics.exe"),
        "analyze",
        str(wav),
        "-o",
        str(out_dir),
        "--recording-id",
        recording_id,
        "--asr-model",
        "nano",
        "--asr-mode",
        "full_file",
        "--diarization-mode",
        "legacy",
        "--window-s",
        "1.5",
        "--hop-s",
        "0.75",
        "--speaker-count",
        "auto",
        "--language",
        "en",
        "--preload-models",
    ]
    if extra:
        cmd.extend(extra)

    # Peak RSS of this process tree approximation: track parent after wait via psutil children
    proc_rss0 = rss_gb()
    t0 = time.perf_counter()
    cpu0 = time.process_time()
    # Use subprocess and poll child memory
    p = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    peak = 0.0
    try:
        child = psutil.Process(p.pid)
        while p.poll() is None:
            try:
                mem = child.memory_info().rss
                for c in child.children(recursive=True):
                    try:
                        mem += c.memory_info().rss
                    except Exception:
                        pass
                peak = max(peak, mem / (1024**3))
            except Exception:
                pass
            time.sleep(0.5)
        out_text = p.stdout.read() if p.stdout else ""
    finally:
        pass
    wall = time.perf_counter() - t0
    cpu = time.process_time() - cpu0
    log_path = BENCH / "logs" / f"{recording_id}_{out_dir.name}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(out_text or "", encoding="utf-8")

    result_path = out_dir / recording_id / "result.json"
    p1 = out_dir / recording_id / "p1_summary.json"
    p2 = out_dir / recording_id / "p2_summary.json"
    meta = {
        "recording_id": recording_id,
        "cmd": cmd,
        "exit_code": p.returncode,
        "wall_s": round(wall, 3),
        "parent_cpu_s": round(cpu, 3),
        "peak_ram_gb_sampled": round(peak, 3),
        "parent_rss_start_gb": round(proc_rss0, 3),
        "result_exists": result_path.is_file(),
    }
    if result_path.is_file():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        dur = float((result.get("meta") or {}).get("duration_s") or 0)
        meta["audio_duration_s"] = dur
        meta["e2e_rtf"] = round(wall / dur, 4) if dur else None
        meta["pipeline_rtf_reported"] = (result.get("run") or {}).get("rtf")
        meta["metrics"] = result.get("metrics")
        meta["stage_timings_s"] = (result.get("meta") or {}).get("stage_timings_s")
    if p1.is_file():
        meta["p1"] = json.loads(p1.read_text(encoding="utf-8"))
    if p2.is_file():
        meta["p2"] = json.loads(p2.read_text(encoding="utf-8"))
    return meta


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--asr-assist", action="store_true")
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--rid", required=True)
    ap.add_argument("--wav", type=Path, required=True)
    ap.add_argument("--tag", default="baseline_legacy")
    ap.add_argument("--extra", nargs="*", default=None)
    args = ap.parse_args()
    if args.asr_assist:
        out = ANN / f"{args.rid}_asr_assist.jsonl"
        print(json.dumps(asr_assist(args.wav, out), indent=2))
    if args.analyze:
        out_dir = OUT_ROOT / args.tag
        print(json.dumps(run_analyze(args.wav, out_dir, recording_id=args.rid, extra=args.extra), indent=2))
