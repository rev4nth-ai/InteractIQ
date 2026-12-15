#!/usr/bin/env python3
"""ASR microbenches for optimization_master (90s crop of yt_classroom_4m30)."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "evaluation" / "youtube_quick_test" / "audio" / "yt_classroom_4m30.wav"
OUT = ROOT / "evaluation" / "optimization_master" / "asr"
CROP_S = 90.0


def rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


def bag_delta(a, b):
    ca, cb = Counter(w.text.lower() for w in a), Counter(w.text.lower() for w in b)
    return {
        "missing": int(sum((ca - cb).values())),
        "extra": int(sum((cb - ca).values())),
        "a_words": len(a),
        "b_words": len(b),
    }


def main() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import (
        load_asr,
        reset_asr_cache,
        transcribe_waveform,
        warmup_asr,
    )
    from classroom_analytics.runtime import configure_cpu_threads

    OUT.mkdir(parents=True, exist_ok=True)
    audio = load_wav(WAV)
    n = int(CROP_S * audio.sample_rate)
    crop = np.ascontiguousarray(audio.waveform[:n], dtype=np.float32)

    # Keep the matrix small — full Nano generate is slow on CPU.
    configs = [
        {"tag": "chunk18_ov2_b2_t4", "chunk_s": 18.0, "overlap": 2.0, "batch": 2, "threads": 4},
        {"tag": "chunk18_ov1_b2_t4", "chunk_s": 18.0, "overlap": 1.0, "batch": 2, "threads": 4},
        {"tag": "chunk24_ov1_b2_t4", "chunk_s": 24.0, "overlap": 1.0, "batch": 2, "threads": 4},
    ]

    reset_asr_cache()
    configure_cpu_threads(4)
    load_asr("nano")
    warmup_asr("nano")

    rows = []
    ref = None
    for cfg in configs:
        configure_cpu_threads(cfg["threads"])
        t0 = time.perf_counter()
        res = transcribe_waveform(
            crop,
            asr_model="nano",
            language="en",
            chunk_s=cfg["chunk_s"],
            chunk_overlap_s=cfg["overlap"],
            chunk_batch_size=cfg["batch"],
        )
        wall = time.perf_counter() - t0
        if ref is None:
            ref = res.words
            delta = {"missing": 0, "extra": 0, "a_words": len(ref), "b_words": len(ref)}
        else:
            delta = bag_delta(ref, res.words)
        row = {
            **cfg,
            "wall_s": round(wall, 3),
            "rtf": round(wall / CROP_S, 4),
            "rss_mb": round(rss_mb(), 1),
            "preview": res.full_text[:160],
            **delta,
        }
        rows.append(row)
        print(json.dumps(row, indent=2))

    doc = {"crop_s": CROP_S, "reference": "chunk18_ov2_b2_t4", "rows": rows}
    (OUT / "asr_microbench_90s.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print("Wrote", OUT / "asr_microbench_90s.json")


if __name__ == "__main__":
    main()
