#!/usr/bin/env python3
"""
Fast Phase 11 diarization check: reuse existing ASR words, re-run VAD recovery + P2–P4.

Does not overwrite Phase 10 trees; writes under outputs/phase11/<rid>/.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def load_words(transcript_jsonl: Path):
    from classroom_analytics.pipeline.asr import Word

    words = []
    for line in transcript_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        words.append(
            Word(
                text=row["text"],
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                language=row.get("language", "en"),
            )
        )
    return words


def main() -> int:
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--rid", required=True)
    p.add_argument("--src-result-dir", type=Path, default=None)
    args = p.parse_args()
    rid = args.rid
    src = args.src_result_dir or (ROOT / "outputs" / "phase10" / rid)
    wav_path = ROOT / "data" / "raw" / f"{rid}.wav"
    out = ROOT / "outputs" / "phase11" / rid
    out.mkdir(parents=True, exist_ok=True)

    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.asr import AsrResult
    from classroom_analytics.pipeline.p2 import run_p2
    from classroom_analytics.pipeline.p3 import run_p3
    from classroom_analytics.pipeline.p4 import run_p4
    from classroom_analytics.pipeline.speech_recovery import recover_speech_segments
    from classroom_analytics.pipeline.vad import run_vad
    from classroom_analytics.runtime import configure_cpu_threads

    configure_cpu_threads(4)
    audio = load_wav(wav_path)
    words = load_words(src / "transcript.jsonl")
    asr = AsrResult(
        words=words,
        full_text=" ".join(w.text for w in words),
        model_id="reuse/phase10",
        language_request="en",
    )

    vad = run_vad(audio.waveform, audio.sample_rate)
    vad, stats = recover_speech_segments(
        audio.waveform, audio.sample_rate, vad, words=words, duration_s=audio.duration_s
    )
    print("recovery", stats)

    p2 = run_p2(audio, vad, out, recording_id=rid, speaker_count="auto")
    p3 = run_p3(p2.segments, out, recording_id=rid, words=words, teacher_rule="T1+T2")
    p4 = run_p4(
        recording_id=rid,
        out_dir=out,
        audio_basename=wav_path.name,
        duration_s=audio.duration_s,
        segments=p2.segments,
        role_decision=p3.decision,
        words=words,
        vad_segments=vad,
        asr_model_id=asr.model_id,
        speaker_count_method=p2.clustering.method,
        realtime_factor=None,
    )
    print(
        json.dumps(
            {
                "rid": rid,
                "k": p2.clustering.k,
                "method": p2.clustering.method,
                "roles": p3.decision.role_map,
                "metrics": json.loads(p4.result_path.read_text(encoding="utf-8"))["metrics"],
                "speakers": json.loads(p4.result_path.read_text(encoding="utf-8"))["speakers"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
