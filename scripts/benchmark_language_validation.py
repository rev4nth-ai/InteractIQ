#!/usr/bin/env python3
"""
Fair Mandarin fixture language validation bench.

Runs full_file / per_segment × zh / auto (never en) on opensource_2spk_60s.wav.
Writes reports/language_validation_raw.json
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")


def _log(msg: str) -> None:
    print(msg, flush=True)


def _ts_ok(words, duration_s: float) -> dict:
    issues = []
    for i, w in enumerate(words):
        if w.start_s < -0.05:
            issues.append(f"[{i}] start<0")
        if w.end_s + 1e-3 < w.start_s:
            issues.append(f"[{i}] end<start")
        if w.start_s > duration_s + 0.5:
            issues.append(f"[{i}] start>dur")
        if i and w.start_s + 1e-3 < words[i - 1].start_s:
            issues.append(f"[{i}] unordered")
    return {"ok": not issues, "issues": issues[:20], "n": len(words)}


def _script_counts(text: str) -> dict:
    from classroom_analytics.language_tags import script_name

    c: Counter[str] = Counter()
    for ch in text:
        s = script_name(ch)
        if s:
            c[s] += 1
    return dict(c.most_common(8))


def main() -> int:
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline import asr as asr_mod
    from classroom_analytics.pipeline.asr import (
        load_asr,
        transcribe_segments,
        transcribe_waveform,
    )
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.runtime import configure_cpu_threads

    path = ROOT / "data" / "raw" / "opensource_2spk_60s.wav"
    if not path.is_file():
        print(f"MISSING {path}", file=sys.stderr)
        return 2

    thr = configure_cpu_threads()
    asr_mod._processor = None
    asr_mod._model = None
    asr_mod._loaded_model_id = None

    results: dict = {
        "fixture": path.name,
        "note": "Never uses language=en. Warm ASR after single load_asr.",
        "hardware": thr,
        "configs": [],
    }

    _log("=== load_asr(nano) ===")
    t0 = time.perf_counter()
    load_asr("nano")
    results["model_load_s"] = time.perf_counter() - t0
    _log(f"load_asr: {results['model_load_s']:.3f}s")

    audio = load_wav(path)
    dur = audio.duration_s
    vad = run_vad(audio.waveform, audio.sample_rate)
    vad_segs = [(s.start_s, s.end_s) for s in vad]
    results["duration_s"] = dur
    results["num_vad_segments"] = len(vad)
    results["speech_s"] = sum(s.duration_s for s in vad)

    configs = [
        ("full_file", "zh"),
        ("per_segment", "zh"),
        ("full_file", "auto"),
        ("per_segment", "auto"),
    ]

    for mode, lang_label in configs:
        language = None if lang_label == "auto" else lang_label
        _log(f"\n=== {mode} language={lang_label} ===")
        runs = []
        for i in range(2):
            t1 = time.perf_counter()
            if mode == "full_file":
                out = transcribe_waveform(
                    audio.waveform, asr_model="nano", language=language
                )
            else:
                out = transcribe_segments(
                    audio.waveform,
                    audio.sample_rate,
                    vad_segs,
                    asr_model="nano",
                    language=language,
                    pad_s=0.15,
                )
            wall = time.perf_counter() - t1
            langs = Counter(w.language for w in out.words)
            run = {
                "run": i + 1,
                "asr_wall_s": wall,
                "asr_rtf": wall / dur,
                "num_words": len(out.words),
                "language_request": out.language_request,
                "word_language_counts": dict(langs),
                "full_text_preview": (out.full_text or "")[:600],
                "script_counts": _script_counts(out.full_text or ""),
                "timestamp_check": _ts_ok(out.words, dur),
                "words_sample": [
                    {
                        "text": w.text,
                        "start_s": round(w.start_s, 3),
                        "end_s": round(w.end_s, 3),
                        "language": w.language,
                    }
                    for w in out.words[:25]
                ],
            }
            runs.append(run)
            _log(
                f"  run{i+1}: {wall:.2f}s RTF={run['asr_rtf']:.3f} "
                f"words={run['num_words']} langs={dict(langs)} "
                f"ts_ok={run['timestamp_check']['ok']}"
            )

        walls = [r["asr_wall_s"] for r in runs]
        entry = {
            "asr_mode": mode,
            "language": lang_label,
            "runs": runs,
            "asr_wall_mean_s": sum(walls) / len(walls),
            "asr_rtf_mean": (sum(walls) / len(walls)) / dur,
            "num_words_last": runs[-1]["num_words"],
            "word_language_counts_last": runs[-1]["word_language_counts"],
            "preview_last": runs[-1]["full_text_preview"],
            "script_counts_last": runs[-1]["script_counts"],
        }
        results["configs"].append(entry)

        out_path = ROOT / "reports" / "language_validation_raw.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    out_path = ROOT / "reports" / "language_validation_raw.json"
    out_path.write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    _log(f"\nWrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
