#!/usr/bin/env python3
"""Function-level Nano full_file ASR profile + safe chunk experiments."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import psutil
import torch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "phase12" / "performance"


def rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


def profile_stages(wav_path: Path, threads: int) -> dict:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import load_asr, warmup_asr, Word
    from classroom_analytics.language_tags import tag_language_for_text
    from classroom_analytics.constants import (
        LANGUAGE_MISMATCH,
        UNSUPPORTED_LANGUAGE,
        UNSUPPORTED_TEXT,
    )
    from classroom_analytics.runtime import configure_cpu_threads

    configure_cpu_threads(threads)
    audio = load_wav(wav_path)
    load_asr("nano")
    warmup_asr("nano")
    processor, model, model_id = load_asr("nano")
    device = torch.device("cpu")
    waveform = np.ascontiguousarray(audio.waveform, dtype=np.float32)

    t0 = time.perf_counter()
    inputs = processor.apply_transcription_request(
        waveform, language="en", transcript_mode="verbatim"
    )
    preprocess_s = time.perf_counter() - t0
    inputs = inputs.to(device, dtype=model.dtype)
    n_chunks = int(inputs["input_features"].shape[0]) if "input_features" in inputs else -1
    # also try common keys
    feat_key = None
    for k in inputs:
        if hasattr(inputs[k], "shape"):
            feat_key = k
            break
    shapes = {k: list(v.shape) if hasattr(v, "shape") else type(v).__name__ for k, v in inputs.items()}

    t0 = time.perf_counter()
    with torch.inference_mode():
        outputs = model.generate(
            **inputs,
            return_alignment_logits=True,
            use_cache=True,
        )
    generate_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    transcripts = processor.decode(
        outputs.sequences,
        skip_special_tokens=True,
        audio_chunk_index=inputs.get("audio_chunk_index"),
    )
    decode_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    aligned = processor.align_word_timestamps(
        transcripts if isinstance(transcripts, list) else [transcripts],
        outputs.alignment_logits,
        inputs["attention_mask"],
        language="en",
        audio_chunk_index=inputs.get("audio_chunk_index"),
    )
    align_s = time.perf_counter() - t0

    aligned_list = [aligned] if isinstance(aligned, dict) else list(aligned)
    words = []
    for item in aligned_list:
        for ch in item.get("chunks") or []:
            wtext = (ch.get("text") or "").strip()
            if not wtext:
                continue
            ts = ch.get("timestamp") or (None, None)
            words.append(
                {
                    "text": wtext,
                    "start_s": float(ts[0] or 0.0),
                    "end_s": float(ts[1] or 0.0),
                }
            )

    total = preprocess_s + generate_s + decode_s + align_s
    return {
        "fixture": str(wav_path.name),
        "duration_s": audio.duration_s,
        "threads": threads,
        "model_id": model_id,
        "n_batch_rows": n_chunks if n_chunks > 0 else shapes.get(feat_key or "", []),
        "input_shapes": shapes,
        "preprocess_s": round(preprocess_s, 3),
        "generate_s": round(generate_s, 3),
        "decode_s": round(decode_s, 3),
        "align_s": round(align_s, 3),
        "total_s": round(total, 3),
        "asr_rtf": round(total / audio.duration_s, 4),
        "words": len(words),
        "rss_mb": round(rss_mb(), 1),
        "generate_pct": round(100 * generate_s / total, 1),
    }


def bench_manual_chunks(wav_path: Path, chunk_s: float, overlap_s: float, threads: int) -> dict:
    """Safe overlapping chunking: stitch words with boundary dedupe."""
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import (
        load_asr,
        warmup_asr,
        transcribe_waveform,
        dedupe_boundary_words,
        Word,
    )
    from classroom_analytics.runtime import configure_cpu_threads

    configure_cpu_threads(threads)
    audio = load_wav(wav_path)
    load_asr("nano")
    warmup_asr("nano")

    # baseline
    t0 = time.perf_counter()
    base = transcribe_waveform(audio.waveform, asr_model="nano", language="en")
    base_s = time.perf_counter() - t0

    sr = audio.sample_rate
    hop = max(0.5, chunk_s - overlap_s)
    starts = []
    t = 0.0
    while t < audio.duration_s - 0.25:
        starts.append(t)
        t += hop
    if not starts or starts[-1] + chunk_s < audio.duration_s - 0.1:
        starts.append(max(0.0, audio.duration_s - chunk_s))

    t0 = time.perf_counter()
    all_words: list[Word] = []
    for st in starts:
        en = min(audio.duration_s, st + chunk_s)
        i0 = int(st * sr)
        i1 = int(en * sr)
        clip = audio.waveform[i0:i1]
        if clip.size < int(0.35 * sr):
            continue
        part = transcribe_waveform(clip, asr_model="nano", language="en")
        for w in part.words:
            all_words.append(
                Word(
                    text=w.text,
                    start_s=w.start_s + st,
                    end_s=w.end_s + st,
                    language=w.language,
                )
            )
    # Prefer words fully inside non-overlap core; dedupe near boundaries
    merged = dedupe_boundary_words(all_words, time_tol_s=0.12)
    chunk_s_wall = time.perf_counter() - t0

    from collections import Counter

    c_b = Counter(w.text.lower() for w in base.words)
    c_c = Counter(w.text.lower() for w in merged)
    return {
        "mode": f"overlap_chunks_{chunk_s}s_ov{overlap_s}",
        "threads": threads,
        "n_chunks": len(starts),
        "baseline_full_file_s": round(base_s, 3),
        "chunked_s": round(chunk_s_wall, 3),
        "baseline_words": len(base.words),
        "chunked_words": len(merged),
        "missing_vs_baseline": int(sum((c_b - c_c).values())),
        "extra_vs_baseline": int(sum((c_c - c_b).values())),
        "speedup": round(base_s / max(chunk_s_wall, 1e-9), 3),
        "adopt": False,
        "reason": "slower or quality delta" if chunk_s_wall >= base_s * 0.95 else "candidate",
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    wav = ROOT / "data" / "raw" / "opensource_2spk_30s.wav"
    rows = []
    for thr in (2, 4, 6, 8):
        rows.append(profile_stages(wav, thr))
        print("PROFILE", json.dumps(rows[-1], indent=2))

    chunk_rows = []
    for chunk_s, ov in ((15.0, 1.5), (20.0, 2.0), (10.0, 1.0)):
        r = bench_manual_chunks(wav, chunk_s, ov, threads=4)
        chunk_rows.append(r)
        print("CHUNK", json.dumps(r, indent=2))
        # stop early if clearly worse
        if r["chunked_s"] > r["baseline_full_file_s"] * 1.3:
            break

    report = {
        "stage_profiles": rows,
        "chunk_benches": chunk_rows,
        "default_remains": "full_file nano threads=4",
        "note": "Preserve word timestamps; do not drop alignment logits.",
    }
    path = OUT / "asr_nano_stage_profile.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("WROTE", path)


if __name__ == "__main__":
    main()
