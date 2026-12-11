#!/usr/bin/env python3
"""Phase 11 controlled CPU microbench — does not overwrite phase10_* reports."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "data" / "raw" / "opensource_2spk_30s.wav"
OUT = ROOT / "reports" / "phase11_performance.json"


def main() -> int:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    import psutil

    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline import asr as asr_mod
    from classroom_analytics.pipeline import embeddings as emb_mod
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

    configure_cpu_threads(4, asr_mode="full_file")
    asr_mod._processor = None
    asr_mod._model = None
    asr_mod._loaded_model_id = None

    t0 = time.perf_counter()
    asr_mod.load_asr("nano")
    rows.append({"experiment": "cold_asr_load", "wall_s": round(time.perf_counter() - t0, 3)})

    t0 = time.perf_counter()
    warm_s = asr_mod.warmup_asr("nano", seconds=1.0)
    rows.append({"experiment": "warmup_asr", "wall_s": round(warm_s, 3), "timed_out_of_rtf": True})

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
            "use_cache": True,
        }
    )

    emb_mod._classifier = None
    t0 = time.perf_counter()
    emb_mod.load_ecapa()
    preload_s = time.perf_counter() - t0
    out_dir = ROOT / "outputs" / "_phase11_profile"
    out_dir.mkdir(parents=True, exist_ok=True)

    configure_cpu_threads(4, asr_mode="full_file")
    rss0 = rss()
    t0 = time.perf_counter()
    p1 = run_p1(
        AUDIO,
        out_dir,
        recording_id="p11_full",
        asr_model="nano",
        language="en",
        asr_mode="full_file",
    )
    p2 = run_p2(p1.audio, p1.vad_segments, out_dir, recording_id="p11_full", speaker_count="auto")
    wall = time.perf_counter() - t0
    rows.append(
        {
            "experiment": "full_pipeline_warm_p1_p2",
            "threads": 4,
            "preload_ecapa_s": round(preload_s, 3),
            "wall_s": round(wall, 3),
            "rtf": round(wall / dur, 3),
            "asr_s": round(p1.timings_s.get("asr_s", 0), 3),
            "speech_recovery_s": round(p1.timings_s.get("speech_recovery_s", 0), 3),
            "embed_s": round(p2.timings_s.get("embed_s", 0), 3),
            "cluster_s": round(p2.timings_s.get("cluster_s", 0), 3),
            "peak_rss_mb": round(rss(), 1),
            "rss_delta_mb": round(rss() - rss0, 1),
            "note": "30s clip microbench — not proof of 40min RTF<1",
        }
    )

    # Reference: Phase 10 sustained 600s RTF remained >>1 (immutable baseline).
    doc = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "audio": str(AUDIO),
        "duration_s": dur,
        "approved_asr": "CohereLabs/cohere-transcribe-2.0-nano",
        "rows": rows,
        "sustained_600s": {
            "ran_this_phase": False,
            "reason": "No mentor-approved ASR path change; Phase 10 sustained RTF>>1 still applies",
            "phase10_a_600s_rtf": 7.95,
            "phase10_c_600s_rtf": 3.11,
        },
    }
    OUT.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(json.dumps(doc, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
