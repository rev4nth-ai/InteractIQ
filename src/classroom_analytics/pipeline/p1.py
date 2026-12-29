"""P1 orchestration: validate audio → VAD → ASR → stage artifacts."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from classroom_analytics.audio import AudioData, load_wav
from classroom_analytics.pipeline.asr import AsrResult, AsrSize, Word, recover_skipped_speech, transcribe_waveform
from classroom_analytics.pipeline.vad import VadSegment, run_vad, segments_to_jsonable

AsrMode = Literal["full_file", "per_segment", "auto"]

# Prefer VAD-gated ASR when speech fraction is low (FAILURES.md ASR loops /
# Phase 8/10 audit). Dense lectures stay on full_file.
_AUTO_PER_SEGMENT_SPEECH_FRAC = 0.55


def resolve_asr_mode(
    requested: AsrMode,
    vad_segments: list[VadSegment],
    duration_s: float,
) -> AsrMode:
    """Map ``auto`` → full_file or per_segment from measured speech fraction."""
    if requested != "auto":
        return requested
    if duration_s <= 0:
        return "full_file"
    speech = sum(max(0.0, s.end_s - s.start_s) for s in vad_segments)
    frac = speech / duration_s
    return "per_segment" if frac < _AUTO_PER_SEGMENT_SPEECH_FRAC else "full_file"


@dataclass
class P1Artifacts:
    recording_id: str
    out_dir: Path
    audio: AudioData
    vad_segments: list[VadSegment]
    asr: AsrResult
    timings_s: dict[str, float]
    realtime_factor: float

    @property
    def vad_path(self) -> Path:
        return self.out_dir / "vad_segments.json"

    @property
    def transcript_path(self) -> Path:
        return self.out_dir / "transcript.jsonl"

    @property
    def summary_path(self) -> Path:
        return self.out_dir / "p1_summary.json"


def run_p1(
    audio_path: Path,
    out_dir: Path,
    *,
    recording_id: str | None = None,
    asr_model: AsrSize = "nano",
    language: str | None = "en",
    force_resample: bool = False,
    asr_mode: AsrMode = "full_file",
    vad_pad_s: float = 0.15,
) -> P1Artifacts:
    """
    Run P1 and write:
      - vad_segments.json
      - transcript.jsonl  (one word per line)
      - p1_summary.json   (timings, RTF, counts)

    ``asr_mode``:
      - ``full_file`` (default): entire waveform → ASR (unchanged).
      - ``per_segment``: experimental VAD-gated ASR with context padding.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = recording_id or Path(audio_path).stem

    timings: dict[str, float] = {}
    t0 = time.perf_counter()

    t = time.perf_counter()
    audio = load_wav(Path(audio_path), force_resample=force_resample)
    timings["load_s"] = time.perf_counter() - t

    t = time.perf_counter()
    vad_segments = run_vad(audio.waveform, audio.sample_rate)
    timings["vad_s"] = time.perf_counter() - t

    effective_mode = resolve_asr_mode(asr_mode, vad_segments, audio.duration_s)

    t = time.perf_counter()
    if effective_mode == "per_segment":
        from classroom_analytics.pipeline.asr import transcribe_segments

        asr = transcribe_segments(
            audio.waveform,
            audio.sample_rate,
            [(s.start_s, s.end_s) for s in vad_segments],
            asr_model=asr_model,
            language=language,
            pad_s=vad_pad_s,
        )
    else:
        asr = transcribe_waveform(
            audio.waveform,
            asr_model=asr_model,
            language=language,
        )
    recovered: list[Word] = []
    if effective_mode != "per_segment":
        recovered = recover_skipped_speech(
            audio.waveform, [(s.start_s, s.end_s) for s in vad_segments], asr.words, asr_model=asr_model, language=language
        )
        asr.words = sorted([*asr.words, *recovered], key=lambda w: w.start_s)
    timings["asr_s"] = time.perf_counter() - t

    # Phase 11: recover quiet/audience speech Silero missed (ASR words + energy).
    t = time.perf_counter()
    from classroom_analytics.pipeline.speech_recovery import recover_speech_segments

    vad_segments, recovery_stats = recover_speech_segments(
        audio.waveform,
        audio.sample_rate,
        vad_segments,
        words=list(asr.words),
        duration_s=audio.duration_s,
    )
    timings["speech_recovery_s"] = time.perf_counter() - t
    timings["total_s"] = time.perf_counter() - t0

    rtf = timings["total_s"] / audio.duration_s if audio.duration_s > 0 else float("inf")

    if effective_mode != "per_segment":
        from classroom_analytics.pipeline.asr import resolve_asr_chunking

        asr_chunking = resolve_asr_chunking(audio.duration_s)
    else:
        asr_chunking = {
            "path": "per_segment",
            "chunk_s": 0.0,
            "overlap_s": 0.0,
            "batch_size": 1,
        }

    artifacts = P1Artifacts(
        recording_id=rid,
        out_dir=out_dir,
        audio=audio,
        vad_segments=vad_segments,
        asr=asr,
        timings_s=timings,
        realtime_factor=rtf,
    )
    _write_artifacts(
        artifacts,
        asr_mode=effective_mode,
        vad_pad_s=vad_pad_s,
        requested_asr_mode=asr_mode,
        recovery_stats=recovery_stats,
        asr_chunking={**asr_chunking, "skipped_words_recovered": len(recovered)},
    )
    return artifacts


def _write_artifacts(
    art: P1Artifacts,
    *,
    asr_mode: AsrMode = "full_file",
    vad_pad_s: float = 0.15,
    requested_asr_mode: AsrMode | None = None,
    recovery_stats: dict[str, int] | None = None,
    asr_chunking: dict[str, float | int | str] | None = None,
) -> None:
    vad_doc = {
        "recording_id": art.recording_id,
        "sample_rate_hz": art.audio.sample_rate,
        "duration_s": art.audio.duration_s,
        "num_segments": len(art.vad_segments),
        "speech_s": sum(s.duration_s for s in art.vad_segments),
        "speech_recovery": recovery_stats or {},
        "segments": segments_to_jsonable(art.vad_segments),
    }
    art.vad_path.write_text(json.dumps(vad_doc, indent=2), encoding="utf-8")

    with art.transcript_path.open("w", encoding="utf-8") as f:
        for i, w in enumerate(art.asr.words):
            row = _word_row(i, w)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    speech_s = sum(s.duration_s for s in art.vad_segments)
    summary: dict[str, Any] = {
        "phase": "P1",
        "recording_id": art.recording_id,
        "audio_path_basename": art.audio.path.name,
        "duration_s": art.audio.duration_s,
        "device": "cpu",
        "asr_mode": asr_mode,
        "requested_asr_mode": requested_asr_mode or asr_mode,
        "asr_chunking": asr_chunking or {},
        "vad_pad_s": vad_pad_s if asr_mode == "per_segment" else None,
        "asr_model_id": art.asr.model_id,
        "language_request": art.asr.language_request,
        "num_vad_segments": len(art.vad_segments),
        "speech_s": speech_s,
        "speech_recovery": recovery_stats or {},
        "num_words": len(art.asr.words),
        "num_unsupported_words": sum(
            1 for w in art.asr.words if w.language == "unsupported"
        ),
        "num_language_mismatch_words": sum(
            1 for w in art.asr.words if w.language == "language_mismatch"
        ),
        "timings_s": art.timings_s,
        "realtime_factor": art.realtime_factor,
        "artifacts": {
            "vad_segments": art.vad_path.name,
            "transcript": art.transcript_path.name,
        },
        "full_text_preview": art.asr.full_text[:500],
    }
    art.summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")


def _word_row(index: int, w: Word) -> dict[str, Any]:
    return {
        "index": index,
        "text": w.text,
        "start_s": round(w.start_s, 3),
        "end_s": round(w.end_s, 3),
        "language": w.language,
    }
