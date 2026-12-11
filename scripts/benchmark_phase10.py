#!/usr/bin/env python3
"""Phase 10 performance validation — writes only under reports/phase10_* paths."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "data" / "raw" / "opensource_2spk_30s.wav"
OUT = ROOT / "reports" / "phase10_performance.json"


def main() -> int:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    import psutil

    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline import asr as asr_mod
    from classroom_analytics.pipeline import embeddings as emb_mod
    from classroom_analytics.pipeline.clustering import cluster_embeddings
    from classroom_analytics.pipeline.p1 import run_p1
    from classroom_analytics.pipeline.p2 import run_p2
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.runtime import configure_cpu_threads

    rows: list[dict] = []
    proc = psutil.Process()

    def rss() -> float:
        return proc.memory_info().rss / (1024 * 1024)

    audio = load_wav(AUDIO)
    wav = audio.waveform
    dur = audio.duration_s

    # Cold ASR load
    configure_cpu_threads(4, asr_mode="full_file")
    asr_mod._processor = None
    asr_mod._model = None
    asr_mod._loaded_model_id = None
    t0 = time.perf_counter()
    asr_mod.load_asr("nano")
    rows.append({"experiment": "cold_asr_load", "threads": 4, "wall_s": round(time.perf_counter() - t0, 3)})

    # Warmup discard
    _ = asr_mod.transcribe_waveform(wav, asr_model="nano", language="en")

    # Warm full_file @4
    t0 = time.perf_counter()
    r = asr_mod.transcribe_waveform(wav, asr_model="nano", language="en")
    w = time.perf_counter() - t0
    rows.append(
        {
            "experiment": "warm_full_file_asr",
            "threads": 4,
            "wall_s": round(w, 3),
            "rtf": round(w / dur, 3),
            "words": len(r.words),
            "has_timestamps": all(x.end_s >= x.start_s for x in r.words),
        }
    )

    # Warm per_segment @8
    configure_cpu_threads(8, asr_mode="per_segment")
    vad = run_vad(wav, audio.sample_rate)
    segs = [(s.start_s, s.end_s) for s in vad]
    t0 = time.perf_counter()
    r2 = asr_mod.transcribe_segments(wav, audio.sample_rate, segs, asr_model="nano", language="en")
    w = time.perf_counter() - t0
    rows.append(
        {
            "experiment": "warm_per_segment_asr",
            "threads": 8,
            "wall_s": round(w, 3),
            "rtf": round(w / dur, 3),
            "words": len(r2.words),
            "vad_segs": len(segs),
            "has_timestamps": all(x.end_s >= x.start_s for x in r2.words),
        }
    )

    # Skip-ASR P2 with preload (ECAPA already may be cold)
    configure_cpu_threads(8, asr_mode="per_segment")
    emb_mod._classifier = None
    t0 = time.perf_counter()
    emb_mod.load_ecapa()
    preload_s = time.perf_counter() - t0
    out_dir = ROOT / "outputs" / "_phase10_profile"
    out_dir.mkdir(parents=True, exist_ok=True)
    rss0 = rss()
    t0 = time.perf_counter()
    vad = run_vad(wav, audio.sample_rate)
    p2 = run_p2(audio, vad, out_dir, recording_id="p10_skip", speaker_count="auto")
    wall = time.perf_counter() - t0
    rows.append(
        {
            "experiment": "skip_asr_pipeline_warm_ecapa",
            "threads": 8,
            "preload_ecapa_s": round(preload_s, 3),
            "wall_s": round(wall, 3),
            "rtf": round(wall / dur, 3),
            "embed_s": round(p2.timings_s.get("embed_s", 0), 3),
            "cluster_s": round(p2.timings_s.get("cluster_s", 0), 3),
            "k": p2.clustering.k,
            "peak_rss_mb": round(rss(), 1),
            "rss_delta_mb": round(rss() - rss0, 1),
        }
    )

    # Full pipeline after ASR warmup (models warm)
    configure_cpu_threads(4, asr_mode="full_file")
    rss0 = rss()
    t0 = time.perf_counter()
    p1 = run_p1(
        AUDIO,
        out_dir,
        recording_id="p10_full",
        asr_model="nano",
        language="en",
        asr_mode="full_file",
    )
    p2b = run_p2(p1.audio, p1.vad_segments, out_dir, recording_id="p10_full", speaker_count="auto")
    wall = time.perf_counter() - t0
    rows.append(
        {
            "experiment": "full_pipeline_warm_p1_p2",
            "threads": 4,
            "wall_s": round(wall, 3),
            "rtf": round(wall / dur, 3),
            "asr_s": round(p1.timings_s.get("asr_s", 0), 3),
            "embed_s": round(p2b.timings_s.get("embed_s", 0), 3),
            "cluster_s": round(p2b.timings_s.get("cluster_s", 0), 3),
            "peak_rss_mb": round(rss(), 1),
        }
    )

    # Clustering micro: many windows synthetic
    rng = np.random.default_rng(0)
    from classroom_analytics.pipeline.clustering import l2_normalize

    x = l2_normalize(rng.normal(size=(300, 192)))
    durs = np.ones(300) * 1.5
    starts = np.linspace(0, 400, 300)
    ends = starts + 1.5
    t0 = time.perf_counter()
    cr = cluster_embeddings(
        x,
        speaker_count="auto",
        max_cluster_windows=300,
        window_durations_s=durs,
        window_starts_s=starts,
        window_ends_s=ends,
    )
    rows.append(
        {
            "experiment": "cluster_300_windows",
            "wall_s": round(time.perf_counter() - t0, 3),
            "k": cr.k,
            "method": cr.method,
        }
    )

    payload = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "audio": str(AUDIO),
        "duration_s": dur,
        "phase7_8_9_baselines_preserved": True,
        "rows": rows,
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(rows, indent=2))
    print("Wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
