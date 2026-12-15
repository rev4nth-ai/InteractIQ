#!/usr/bin/env python3
"""Compare legacy / teacher_first / biggest_cluster on yt_classroom_4m30 (P2–P4 only)."""

from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "evaluation" / "youtube_quick_test" / "audio" / "yt_classroom_4m30.wav"
BASE = ROOT / "evaluation" / "p1_p4_audit" / "baseline_immutable"
OUT = ROOT / "evaluation" / "p1_p4_audit" / "experiments"


def load_words(path: Path):
    from classroom_analytics.pipeline.asr import Word

    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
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


def main() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from classroom_analytics.audio import load_wav
    from classroom_analytics.pipeline.embeddings import load_ecapa
    from classroom_analytics.pipeline.p2 import run_p2
    from classroom_analytics.pipeline.p3 import run_p3
    from classroom_analytics.pipeline.p4 import run_p4
    from classroom_analytics.pipeline.teacher import TeacherDecision
    from classroom_analytics.pipeline.teacher_first import (
        biggest_cluster_teacher,
        run_teacher_first,
    )
    from classroom_analytics.pipeline.vad import VadSegment
    from classroom_analytics.runtime import configure_cpu_threads
    import numpy as np

    configure_cpu_threads(8)
    load_ecapa()
    audio = load_wav(WAV)
    vad_doc = json.loads((BASE / "vad_segments.json").read_text(encoding="utf-8"))
    vad = [
        VadSegment(start_s=float(s["start_s"]), end_s=float(s["end_s"]))
        for s in vad_doc["segments"]
    ]
    words = load_words(BASE / "transcript.jsonl")

    rows = []
    disagreements = []

    # Shared P2 once
    p2_dir = OUT / "diar_shared_p2"
    p2_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    p2 = run_p2(
        audio,
        vad,
        p2_dir,
        recording_id="yt_classroom_4m30",
        speaker_count="auto",
        window_s=1.5,
        hop_s=0.75,
        ecapa_batch_size=64,
    )
    embed_s = time.perf_counter() - t0

    modes = ["legacy", "teacher_first", "biggest_cluster"]
    timelines = {}
    for mode in modes:
        mode_dir = OUT / f"diar_{mode}"
        mode_dir.mkdir(parents=True, exist_ok=True)
        teacher_talk_override = None
        if mode == "legacy":
            p3 = run_p3(
                p2.segments,
                mode_dir,
                recording_id="yt_classroom_4m30",
                words=words,
                teacher_rule="T1+T2",
            )
            decision = p3.decision
            segments = p2.segments
        elif mode == "teacher_first":
            assert p2.embeddings is not None
            tf = run_teacher_first(
                p2.embeddings,
                p2.windows,
                duration_s=audio.duration_s,
                speaker_count="auto",
            )
            decision = TeacherDecision(
                teacher_speaker_id=tf.teacher_speaker_id,
                role_map=tf.role_map,
                rule="teacher_first",
                confidence=1.0,
            )
            segments = tf.segments
            teacher_talk_override = tf.teacher_talk_s
            (mode_dir / "roles.json").write_text(
                json.dumps(
                    {
                        "teacher_speaker_id": tf.teacher_speaker_id,
                        "role_map": tf.role_map,
                        "teacher_talk_s_independent": tf.teacher_talk_s,
                        "num_students": tf.num_students,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        else:
            durs = np.asarray([w.duration_s for w in p2.windows], dtype=np.float64)
            role_map, teacher_spk, segs = biggest_cluster_teacher(
                p2.embeddings if p2.embeddings is not None else np.zeros((0, 192)),
                p2.windows,
                p2.clustering,
                duration_s=audio.duration_s,
                durations=durs,
            )
            decision = TeacherDecision(
                teacher_speaker_id=teacher_spk,
                role_map=role_map,
                rule="biggest_cluster",
                confidence=0.0,
            )
            segments = segs
            (mode_dir / "roles.json").write_text(
                json.dumps(
                    {"teacher_speaker_id": teacher_spk, "role_map": role_map},
                    indent=2,
                ),
                encoding="utf-8",
            )

        p4 = run_p4(
            recording_id="yt_classroom_4m30",
            out_dir=mode_dir,
            audio_basename=WAV.name,
            duration_s=audio.duration_s,
            segments=segments,
            role_decision=decision,
            words=words,
            vad_segments=vad,
            asr_model_id="CohereLabs/cohere-transcribe-2.0-nano",
            speaker_count_method=p2.clustering.method,
            clustering_method=mode,
            teacher_talk_override_s=teacher_talk_override,
        )
        m = p4.metrics
        rows.append(
            {
                "mode": mode,
                "k": p2.clustering.k,
                "silhouette": p2.clustering.silhouette,
                "scores_by_k": {str(k): v for k, v in p2.clustering.scores_by_k.items()},
                "teacher_id": decision.teacher_speaker_id,
                "confidence": decision.confidence,
                "role_map": decision.role_map,
                "teacher_talk_s": m.teacher_talk_s,
                "student_talk_s": m.student_talk_s,
                "num_students": m.num_distinct_students,
                "q_teacher": m.questions_teacher,
                "q_student": m.questions_student,
            }
        )
        timelines[mode] = p4.result.get("timeline") or []

    # Timestamped disagreements between legacy and teacher_first role at midpoints
    leg = timelines.get("legacy") or []
    tf = timelines.get("teacher_first") or []
    for seg in leg:
        mid = 0.5 * (float(seg["start_s"]) + float(seg["end_s"]))
        role_l = seg.get("role")
        role_t = None
        for s2 in tf:
            if float(s2["start_s"]) <= mid < float(s2["end_s"]):
                role_t = s2.get("role")
                break
        if role_l != role_t and role_l not in (None, "silence") and role_t not in (None, "silence"):
            disagreements.append(
                {
                    "t_s": round(mid, 2),
                    "legacy_role": role_l,
                    "teacher_first_role": role_t,
                    "span_s": [seg["start_s"], seg["end_s"]],
                }
            )
            if len(disagreements) >= 12:
                break

    report = {
        "shared_p2_wall_s": round(embed_s, 3),
        "p2_timings": p2.timings_s,
        "num_windows": len(p2.windows),
        "modes": rows,
        "legacy_vs_teacher_first_disagreements": disagreements,
        "note": (
            "No ground-truth labels for this recording; disagreements are "
            "mode-vs-mode only. Student count / talk splits are predictions."
        ),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "diarization_mode_compare.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
