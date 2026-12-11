"""P4: word assign + questions + metrics → provisional result.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from classroom_analytics import __version__
from classroom_analytics.constants import SAMPLE_RATE_HZ
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.embeddings import ECAPA_SOURCE
from classroom_analytics.pipeline.metrics import (
    ClassroomMetrics,
    build_role_timeline,
    compute_metrics,
)
from classroom_analytics.pipeline.questions import Question, detect_questions
from classroom_analytics.pipeline.teacher import TeacherDecision
from classroom_analytics.pipeline.timeline import SpeakerSegment, speaker_totals
from classroom_analytics.pipeline.vad import VadSegment
from classroom_analytics.pipeline.word_assign import AssignedWord, assign_words


@dataclass
class P4Artifacts:
    recording_id: str
    out_dir: Path
    assigned_words: list[AssignedWord]
    questions: list[Question]
    metrics: ClassroomMetrics
    result: dict[str, Any]

    @property
    def result_path(self) -> Path:
        return self.out_dir / "result.json"

    @property
    def summary_path(self) -> Path:
        return self.out_dir / "p4_summary.json"


def run_p4(
    *,
    recording_id: str,
    out_dir: Path,
    audio_basename: str,
    duration_s: float,
    segments: list[SpeakerSegment],
    role_decision: TeacherDecision,
    words: list[Word] | None,
    vad_segments: list[VadSegment] | None = None,
    asr_model_id: str | None = None,
    speaker_count_method: str = "agglomerative_silhouette",
    clustering_method: str = "average_linkage_cosine",
    realtime_factor: float | None = None,
    pipeline_realtime_factor: float | None = None,
    pipeline_wall_s: float | None = None,
    stage_timings_s: dict[str, Any] | None = None,
    question_method: str = "text",
) -> P4Artifacts:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    role_map = dict(role_decision.role_map)
    teacher_id = role_decision.teacher_speaker_id

    assigned = assign_words(
        words or [],
        segments,
        role_map,
        teacher_id=teacher_id,
    )
    questions = detect_questions(assigned, method=question_method)
    metrics = compute_metrics(
        segments,
        role_map,
        questions,
        duration_s=duration_s,
        vad_segments=vad_segments,
    )
    timeline = build_role_timeline(
        segments, role_map, duration_s=duration_s, vad_segments=vad_segments
    )

    totals = speaker_totals(segments)
    speakers = [
        {
            "speaker_id": spk,
            "role": role_map.get(spk, "student"),
            "total_speech_s": round(totals.get(spk, 0.0), 3),
        }
        for spk in sorted(role_map.keys())
    ]

    # Example questions: prefer mix of teacher + student
    example_ids = _pick_example_questions(questions)

    try:
        tz = ZoneInfo("Asia/Kolkata")
        created = datetime.now(tz).isoformat()
    except Exception:
        created = datetime.now(timezone.utc).isoformat()

    result: dict[str, Any] = {
        "$schema_comment": "PROVISIONAL — pending mentor approval — BEA-473",
        "schema_version": "0.1.0-provisional",
        "meta": {
            "recording_id": recording_id,
            "audio_path_basename": audio_basename,
            "duration_s": round(duration_s, 3),
            "sample_rate_hz": SAMPLE_RATE_HZ,
            "channels": 1,
            "created_at_iso": created,
            "tool_version": __version__,
            "device": "cpu",
            "models": {
                "vad": "silero",
                "asr": asr_model_id or "cohere-transcribe-2.0-nano",
                "embedding": ECAPA_SOURCE,
            },
            "methods": {
                "speaker_count": speaker_count_method,
                "clustering": clustering_method,
                "teacher_rule": role_decision.rule,
                "question_method": "text",
            },
            # P1-only RTF (historical field). Prefer pipeline_realtime_factor for E2E.
            "realtime_factor": realtime_factor if realtime_factor is not None else 0.0,
            "pipeline_realtime_factor": pipeline_realtime_factor,
            "pipeline_wall_s": pipeline_wall_s,
            "stage_timings_s": stage_timings_s or {},
            "privacy": {"audio_exported": False, "labels_only": True},
        },
        "speakers": speakers,
        "metrics": metrics.to_dict(),
        "timeline": timeline,
        "words": [_word_json(w) for w in assigned],
        "questions": [q.to_dict() for q in questions],
        "report_examples": {"example_questions": example_ids},
    }

    art = P4Artifacts(
        recording_id=recording_id,
        out_dir=out_dir,
        assigned_words=assigned,
        questions=questions,
        metrics=metrics,
        result=result,
    )
    art.result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    summary = {
        "phase": "P4",
        "recording_id": recording_id,
        "num_words": len(assigned),
        "num_boundary_words": sum(1 for w in assigned if w.boundary),
        "num_unknown_words": sum(1 for w in assigned if w.speaker_id == "UNKNOWN"),
        "num_questions": len(questions),
        "metrics": metrics.to_dict(),
        "artifacts": {"result": art.result_path.name},
    }
    art.summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return art


def _word_json(w: AssignedWord) -> dict[str, Any]:
    d: dict[str, Any] = {
        "text": w.text,
        "start_s": round(w.start_s, 3),
        "end_s": round(w.end_s, 3),
        "language": w.language,
        "speaker_id": w.speaker_id,
        # Preserve UNKNOWN assignments as role "unknown" (not coerced to student).
        "role": w.role
        if w.role in {"teacher", "student", "unknown"}
        else ("unknown" if w.speaker_id == "UNKNOWN" else "student"),
        "boundary": w.boundary,
    }
    if w.boundary and w.overlap_speakers:
        d["overlap_speakers"] = w.overlap_speakers
        d["assignment_rule"] = w.assignment_rule
    return d


def _pick_example_questions(questions: list[Question], n: int = 3) -> list[str]:
    if not questions:
        return []
    teacher_q = [q for q in questions if q.asker_role == "teacher"]
    student_q = [q for q in questions if q.asker_role == "student"]
    picked: list[Question] = []
    if teacher_q:
        picked.append(teacher_q[0])
    if student_q:
        picked.append(student_q[0])
    for q in questions:
        if len(picked) >= n:
            break
        if q not in picked:
            picked.append(q)
    return [q.id for q in picked[:n]]
