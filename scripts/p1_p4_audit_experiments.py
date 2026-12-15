#!/usr/bin/env python3
"""Controlled P1/P2 experiments for yt_classroom_4m30 audit (CPU-only)."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "evaluation" / "youtube_quick_test" / "audio" / "yt_classroom_4m30.wav"
OUT = ROOT / "evaluation" / "p1_p4_audit" / "experiments"
ASR_CROP_S = 90.0


def rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


def word_bag_delta(a_words, b_words) -> dict:
    ca = Counter(w.text.lower() for w in a_words)
    cb = Counter(w.text.lower() for w in b_words)
    return {
        "a_words": len(a_words),
        "b_words": len(b_words),
        "missing": int(sum((ca - cb).values())),
        "extra": int(sum((cb - ca).values())),
    }


def run_asr_crop() -> dict:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import load_asr, reset_asr_cache, warmup_asr, transcribe_waveform
    from classroom_analytics.runtime import configure_cpu_threads

    audio = load_wav(WAV)
    n = int(ASR_CROP_S * audio.sample_rate)
    crop = np.ascontiguousarray(audio.waveform[:n], dtype=np.float32)
    duration_s = float(crop.shape[0]) / float(audio.sample_rate)

    configure_cpu_threads(4, asr_mode="full_file")
    reset_asr_cache()
    load_asr("nano")
    warmup_asr("nano")

    configs = [
        {"tag": "single_pass", "chunk_s": 0.0, "chunk_batch_size": 2, "threads": 4},
        {"tag": "chunk18_b2_t4", "chunk_s": None, "chunk_batch_size": 2, "threads": 4},
        {"tag": "chunk18_b4_t4", "chunk_s": None, "chunk_batch_size": 4, "threads": 4},
        {"tag": "chunk18_b2_t8", "chunk_s": None, "chunk_batch_size": 2, "threads": 8},
    ]
    rows = []
    baseline_words = None
    for cfg in configs:
        configure_cpu_threads(cfg["threads"], asr_mode="full_file")
        peak0 = rss_mb()
        t0 = time.perf_counter()
        res = transcribe_waveform(
            crop,
            asr_model="nano",
            language="en",
            chunk_s=cfg["chunk_s"],
            chunk_batch_size=cfg["chunk_batch_size"],
        )
        wall = time.perf_counter() - t0
        peak1 = rss_mb()
        if baseline_words is None:
            baseline_words = res.words
            delta = {"a_words": len(res.words), "b_words": len(res.words), "missing": 0, "extra": 0}
        else:
            delta = word_bag_delta(baseline_words, res.words)
        rows.append(
            {
                **cfg,
                "duration_s": duration_s,
                "wall_s": round(wall, 3),
                "rtf": round(wall / duration_s, 4),
                "num_words": len(res.words),
                "rss_mb": round(peak1, 1),
                "rss_delta_mb": round(peak1 - peak0, 1),
                **delta,
                "preview": res.full_text[:180],
            }
        )
        print(json.dumps(rows[-1], indent=2))
    return {"crop_s": ASR_CROP_S, "rows": rows}


def run_ecapa_batches() -> dict:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.embeddings import embed_waveforms, load_ecapa, reset_ecapa_cache
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.pipeline.windows import (
        extract_window_waveforms,
        make_windows,
        window_rms,
    )
    from classroom_analytics.runtime import configure_cpu_threads

    audio = load_wav(WAV)
    vad = run_vad(audio.waveform, audio.sample_rate)
    windows = make_windows(vad, window_s=1.5, hop_s=0.75, min_window_s=0.5)
    wavs = extract_window_waveforms(audio.waveform, audio.sample_rate, windows)
    keep = [i for i, w in enumerate(wavs) if window_rms(w) >= 1e-4]
    wavs = [wavs[i] for i in keep]
    n_win = len(wavs)

    reset_ecapa_cache()
    configure_cpu_threads(4)
    load_ecapa()
    # warm
    _ = embed_waveforms(wavs[:8], batch_size=8)

    configs = [
        {"tag": "b32_t4", "batch_size": 32, "threads": 4},
        {"tag": "b64_t4", "batch_size": 64, "threads": 4},
        {"tag": "b64_t8", "batch_size": 64, "threads": 8},
        {"tag": "b96_t8", "batch_size": 96, "threads": 8},
    ]
    rows = []
    ref = None
    for cfg in configs:
        configure_cpu_threads(cfg["threads"])
        peak0 = rss_mb()
        t0 = time.perf_counter()
        emb = embed_waveforms(wavs, batch_size=cfg["batch_size"])
        wall = time.perf_counter() - t0
        peak1 = rss_mb()
        if ref is None:
            ref = emb
            max_delta = 0.0
        else:
            # Compare L2-normalized rows where both nonzero
            a = ref
            b = emb
            norms = (np.linalg.norm(a, axis=1) > 1e-8) & (np.linalg.norm(b, axis=1) > 1e-8)
            if norms.any():
                cos = np.sum(a[norms] * b[norms], axis=1)
                max_delta = float(np.max(np.abs(1.0 - cos)))
            else:
                max_delta = 0.0
        rows.append(
            {
                **cfg,
                "num_windows": n_win,
                "wall_s": round(wall, 3),
                "s_per_window": round(wall / max(n_win, 1), 4),
                "rss_mb": round(peak1, 1),
                "rss_delta_mb": round(peak1 - peak0, 1),
                "max_cos_delta_vs_b32": round(max_delta, 6),
            }
        )
        print(json.dumps(rows[-1], indent=2))
    return {"rows": rows}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    print("=== ASR crop experiments ===")
    asr = run_asr_crop()
    (OUT / "asr_crop_experiments.json").write_text(json.dumps(asr, indent=2), encoding="utf-8")
    print("=== ECAPA batch experiments ===")
    ecapa = run_ecapa_batches()
    (OUT / "ecapa_batch_experiments.json").write_text(json.dumps(ecapa, indent=2), encoding="utf-8")
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
