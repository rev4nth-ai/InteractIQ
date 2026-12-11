#!/usr/bin/env python3
"""Rescore questions on existing Phase 11 result trees (no ASR/diarization redo)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> int:
    from classroom_analytics.pipeline.asr import Word
    from classroom_analytics.pipeline.p4 import run_p4
    from classroom_analytics.pipeline.teacher import TeacherDecision
    from classroom_analytics.pipeline.timeline import SpeakerSegment
    from classroom_analytics.pipeline.vad import VadSegment

    for rid in ("yt_rec_a", "yt_rec_b", "yt_rec_c"):
        out = ROOT / "outputs" / "phase11" / rid
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        roles = json.loads((out / "roles.json").read_text(encoding="utf-8"))
        timeline = json.loads((out / "timeline.json").read_text(encoding="utf-8"))
        tpath = out / "transcript.jsonl"
        if not tpath.exists():
            tpath = ROOT / "outputs" / "phase10" / rid / "transcript.jsonl"
        words = []
        for line in tpath.read_text(encoding="utf-8").splitlines():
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
        segments = [
            SpeakerSegment(s["speaker_id"], float(s["start_s"]), float(s["end_s"]))
            for s in timeline["segments"]
        ]
        decision = TeacherDecision(
            teacher_speaker_id=roles.get("teacher_speaker_id"),
            role_map=roles.get("role_map") or {},
            rule=roles.get("teacher_rule") or roles.get("rule") or "T1",
            scores_t1=roles.get("scores_t1") or {},
            scores_t2=roles.get("scores_t2") or {},
            evidence=roles.get("evidence") or {},
            confidence=float(roles.get("confidence") or 0.0),
        )
        vad_raw = result.get("vad_segments") or []
        vad = [
            VadSegment(float(s["start_s"]), float(s["end_s"]))
            for s in vad_raw
            if "start_s" in s
        ]
        p4 = run_p4(
            recording_id=rid,
            out_dir=out,
            audio_basename=result.get("audio_basename") or f"{rid}.wav",
            duration_s=float(result.get("duration_s") or timeline.get("duration_s") or 600.0),
            segments=segments,
            role_decision=decision,
            words=words,
            vad_segments=vad or None,
            asr_model_id=result.get("asr_model_id") or "reuse",
            speaker_count_method=result.get("speaker_count_method")
            or "agglomerative_silhouette+mcs",
            realtime_factor=result.get("realtime_factor"),
        )
        nq = len(json.loads(p4.result_path.read_text(encoding="utf-8"))["questions"])
        print(rid, "questions", nq)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
