#!/usr/bin/env python3
"""
Phase 9 ASR/CPU micro-benchmarks (Cohere Nano only — approved model).

Measures wall times; does not invent numbers. Writes CSV + JSON under reports/.
Checkpoints after each experiment so a late failure does not discard earlier rows.
"""

from __future__ import annotations

import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "data" / "raw" / "opensource_2spk_30s.wav"
OUT_CSV = ROOT / "reports" / "phase9_asr_benchmarks.csv"
OUT_JSON = ROOT / "reports" / "phase9_asr_benchmark_raw.json"


def configure_threads(n: int) -> None:
    import os

    import torch

    for key in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[key] = str(n)
    torch.set_num_threads(n)
    try:
        torch.set_num_interop_threads(max(1, min(2, n)))
    except RuntimeError:
        pass


def flush(rows: list[dict]) -> None:
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({k for r in rows for k in r.keys()})
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    payload = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "audio": str(AUDIO),
        "model": "CohereLabs/cohere-transcribe-2.0-nano",
        "rows": rows,
        "phase7_8_baselines_preserved": True,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> int:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline import asr as asr_mod
    from classroom_analytics.pipeline.vad import run_vad

    rows: list[dict] = []
    audio = load_wav(AUDIO)
    wav = audio.waveform
    dur = audio.duration_s

    configure_threads(4)
    asr_mod._processor = None
    asr_mod._model = None
    asr_mod._loaded_model_id = None
    t0 = time.perf_counter()
    asr_mod.load_asr("nano")
    cold_load_s = time.perf_counter() - t0
    rows.append(
        {
            "experiment": "cold_model_load",
            "threads": 4,
            "asr_mode": "n/a",
            "alignment": "n/a",
            "wall_s": round(cold_load_s, 3),
            "audio_s": dur,
            "rtf": None,
            "words": None,
            "note": "load_asr only",
        }
    )
    flush(rows)

    vad = run_vad(wav, audio.sample_rate)
    vad_segs = [(s.start_s, s.end_s) for s in vad]
    speech_s = sum(b - a for a, b in vad_segs)

    def time_full(*, alignment: bool, threads: int, runs: int = 1) -> dict:
        configure_threads(threads)
        walls = []
        n_words = None
        for _ in range(runs):
            t0 = time.perf_counter()
            if alignment:
                res = asr_mod.transcribe_waveform(wav, asr_model="nano", language="en")
                n_words = len(res.words)
            else:
                processor, model, _mid = asr_mod.load_asr("nano")
                import torch

                inputs = processor.apply_transcription_request(
                    np.ascontiguousarray(wav, dtype=np.float32),
                    language="en",
                    transcript_mode="verbatim",
                )
                inputs = inputs.to("cpu", dtype=model.dtype)
                with torch.inference_mode():
                    outputs = model.generate(**inputs, return_alignment_logits=False)
                sequences = getattr(outputs, "sequences", outputs)
                _ = processor.decode(
                    sequences,
                    skip_special_tokens=True,
                    audio_chunk_index=inputs.get("audio_chunk_index"),
                )
                n_words = None
            walls.append(time.perf_counter() - t0)
        mean = float(np.mean(walls))
        return {
            "experiment": "full_file_no_align" if not alignment else "full_file",
            "threads": threads,
            "asr_mode": "full_file",
            "alignment": alignment,
            "wall_s": round(mean, 3),
            "audio_s": dur,
            "rtf": round(mean / dur, 3),
            "words": n_words,
            "note": f"warm mean of {runs}; walls={[round(w, 2) for w in walls]}",
        }

    def time_gated(*, threads: int, runs: int = 1) -> dict:
        configure_threads(threads)
        walls = []
        n_words = 0
        for _ in range(runs):
            t0 = time.perf_counter()
            res = asr_mod.transcribe_segments(
                wav,
                audio.sample_rate,
                vad_segs,
                asr_model="nano",
                language="en",
                pad_s=0.15,
            )
            n_words = len(res.words)
            walls.append(time.perf_counter() - t0)
        mean = float(np.mean(walls))
        return {
            "experiment": "per_segment",
            "threads": threads,
            "asr_mode": "per_segment",
            "alignment": True,
            "wall_s": round(mean, 3),
            "audio_s": dur,
            "speech_s": round(speech_s, 3),
            "rtf": round(mean / dur, 3),
            "words": n_words,
            "note": f"warm mean of {runs}; vad_segs={len(vad_segs)}; walls={[round(w, 2) for w in walls]}",
        }

    # Warm-up generate (discard) so first timed run is warm
    configure_threads(4)
    _ = asr_mod.transcribe_waveform(wav, asr_model="nano", language="en")
    rows.append(
        {
            "experiment": "warmup_discarded",
            "threads": 4,
            "asr_mode": "full_file",
            "alignment": True,
            "wall_s": None,
            "audio_s": dur,
            "rtf": None,
            "words": None,
            "note": "discarded cold-ish first generate after load",
        }
    )
    flush(rows)

    for thr in (2, 4, 8, 12):
        row = time_full(alignment=True, threads=thr, runs=1)
        rows.append(row)
        flush(rows)
        print("DONE", row, flush=True)

    row = time_full(alignment=False, threads=4, runs=1)
    rows.append(row)
    flush(rows)
    print("DONE", row, flush=True)

    for thr in (4, 8):
        row = time_gated(threads=thr, runs=1)
        rows.append(row)
        flush(rows)
        print("DONE", row, flush=True)

    from classroom_analytics.pipeline import embeddings as emb_mod

    emb_mod._classifier = None
    configure_threads(4)
    clip = wav[: audio.sample_rate * 2]
    t0 = time.perf_counter()
    emb_mod.embed_waveforms([clip, clip, clip], batch_size=8)
    e_cold = time.perf_counter() - t0
    t0 = time.perf_counter()
    emb_mod.embed_waveforms([clip, clip, clip], batch_size=8)
    e_warm = time.perf_counter() - t0
    rows.append(
        {
            "experiment": "ecapa_cold_3clips",
            "threads": 4,
            "asr_mode": "n/a",
            "alignment": "n/a",
            "wall_s": round(e_cold, 3),
            "audio_s": 2.0,
            "rtf": None,
            "words": None,
            "note": "includes EncoderClassifier load",
        }
    )
    rows.append(
        {
            "experiment": "ecapa_warm_3clips",
            "threads": 4,
            "asr_mode": "n/a",
            "alignment": "n/a",
            "wall_s": round(e_warm, 3),
            "audio_s": 2.0,
            "rtf": None,
            "words": None,
            "note": "cached classifier",
        }
    )
    # Batch-size sweep warm
    for bs in (1, 4, 8, 16):
        t0 = time.perf_counter()
        emb_mod.embed_waveforms([clip] * 8, batch_size=bs)
        rows.append(
            {
                "experiment": f"ecapa_warm_8clips_bs{bs}",
                "threads": 4,
                "asr_mode": "n/a",
                "alignment": "n/a",
                "wall_s": round(time.perf_counter() - t0, 3),
                "audio_s": 2.0,
                "rtf": None,
                "words": None,
                "note": f"batch_size={bs}",
            }
        )

    flush(rows)
    print(json.dumps(rows, indent=2))
    print("Wrote", OUT_CSV)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
