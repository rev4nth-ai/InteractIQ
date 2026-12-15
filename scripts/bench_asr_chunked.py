#!/usr/bin/env python3
"""Before/after: single-pass vs auto batched-chunk full_file Nano."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "phase12" / "performance"


def main() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import load_asr, warmup_asr, transcribe_waveform
    from classroom_analytics.runtime import configure_cpu_threads

    configure_cpu_threads(4)
    wav_path = ROOT / "data" / "raw" / "opensource_2spk_30s.wav"
    audio = load_wav(wav_path)
    load_asr("nano")
    warmup_asr("nano")

    t0 = time.perf_counter()
    legacy = transcribe_waveform(
        audio.waveform, asr_model="nano", language="en", chunk_s=0.0
    )
    legacy_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    auto = transcribe_waveform(
        audio.waveform, asr_model="nano", language="en", chunk_s=None
    )
    auto_s = time.perf_counter() - t0

    c0 = Counter(w.text.lower() for w in legacy.words)
    c1 = Counter(w.text.lower() for w in auto.words)
    deltas = []
    used = set()
    for bw in legacy.words:
        best_d, best_i = 1e9, None
        for i, aw in enumerate(auto.words):
            if i in used or aw.text.lower() != bw.text.lower():
                continue
            d = abs(aw.start_s - bw.start_s)
            if d < best_d:
                best_d, best_i = d, i
        if best_i is not None and best_d < 0.75:
            used.add(best_i)
            deltas.append(best_d)

    report = {
        "fixture": wav_path.name,
        "duration_s": audio.duration_s,
        "legacy_single_pass_s": round(legacy_s, 3),
        "legacy_rtf": round(legacy_s / audio.duration_s, 4),
        "auto_chunked_s": round(auto_s, 3),
        "auto_rtf": round(auto_s / audio.duration_s, 4),
        "speedup": round(legacy_s / max(auto_s, 1e-9), 3),
        "legacy_words": len(legacy.words),
        "auto_words": len(auto.words),
        "missing": int(sum((c0 - c1).values())),
        "extra": int(sum((c1 - c0).values())),
        "matched": len(deltas),
        "median_start_delta_s": float(np.median(deltas)) if deltas else None,
        "p90_start_delta_s": float(np.percentile(deltas, 90)) if deltas else None,
        "rss_mb": round(psutil.Process().memory_info().rss / (1024 * 1024), 1),
        "adopt": True,
        "default": "auto chunk_s=18 overlap=2 batch=2 when duration>20s",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "asr_batched_chunk_adopt.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
