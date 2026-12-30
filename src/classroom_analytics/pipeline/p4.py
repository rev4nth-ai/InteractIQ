"""P4: word assign + questions + metrics → provisional result.json."""

from __future__ import annotations

import json
import platform
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from classroom_analytics import __version__
from classroom_analytics.constants import SAMPLE_RATE_HZ
from classroom_analytics.pipeline.accounting import talk_account
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.embeddings import ECAPA_SOURCE
from classroom_analytics.pipeline.metrics import (
    ClassroomMetrics,
    build_role_timeline,
    compute_metrics,
    without_overlaps,
)
from classroom_analytics.pipeline.questions import Question, detect_questions
from classroom_analytics.pipeline.speaker_ids import mentor_id_map, remap_role_map
from classroom_analytics.pipeline.teacher import TeacherDecision
from classroom_analytics.pipeline.timeline import SpeakerSegment, speaker_totals
from classroom_analytics.pipeline.vad import VadSegment
from classroom_analytics.pipeline.voice_turns import add_turn_confidence
from classroom_analytics.pipeline.word_assign import (
    AssignedWord,
    assign_words,
    group_sounds_to_unclear,
    keep_sentences_together,
    voices_without_speech,
)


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
    run_cpu: str | None = None,
    run_ram_gb: float | None = None,
    mentor_speaker_ids: bool = True,
    teacher_talk_override_s: float | None = None,
    waveform: Any | None = None,
    sample_rate: int | None = None,
    voices: dict[str, dict[str, Any]] | None = None,
    settled: dict[str, Any] | None = None,
    turn_leads: list[tuple[float, float, float]] | None = None,
) -> P4Artifacts:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    role_map = dict(role_decision.role_map)
    teacher_id = role_decision.teacher_speaker_id
    segs = list(segments)

    # Hybrid ASR coverage: fill brief same-speaker gaps and cover words that
    # fell in silence (classroom miss-rate reduction; no forbidden diarizers).
    if words:
        from classroom_analytics.pipeline.resegmentation import refine_timeline_with_asr

        segs = refine_timeline_with_asr(segs, words, duration_s=duration_s)

    if mentor_speaker_ids:
        id_map = mentor_id_map(role_map, segs, teacher_speaker_id=teacher_id)
        segs = [
            SpeakerSegment(
                speaker_id=id_map.get(s.speaker_id, s.speaker_id),
                start_s=s.start_s,
                end_s=s.end_s,
            )
            for s in segs
        ]
        role_map = remap_role_map(role_map, id_map)
        voices = {
            id_map.get(spk, spk): {**row, "nearest_voice": id_map.get(row.get("nearest_voice"), row.get("nearest_voice"))}
            for spk, row in (voices or {}).items()
        }
        teacher_id = id_map.get(teacher_id, "T")

    assigned = assign_words(
        words or [],
        segs,
        role_map,
        teacher_id=teacher_id,
    )
    assigned, segs, words_moved = keep_sentences_together(assigned, segs)
    assigned, segs = group_sounds_to_unclear(assigned, segs)
    if any(s.speaker_id == "UNKNOWN" for s in segs):
        role_map = {**role_map, "UNKNOWN": "unknown"}
    if not any(s.speaker_id == "SX" for s in segs):
        role_map.pop("SX", None)
    for voice in voices_without_speech(assigned, segs, role_map):
        role_map = {**role_map, voice: "unassigned"}
        assigned = [replace(w, role="unassigned") if w.speaker_id == voice else w for w in assigned]
    questions = detect_questions(
        assigned,
        method=question_method,
        waveform=waveform,
        sample_rate=sample_rate,
    )
    metrics = compute_metrics(
        segs,
        role_map,
        questions,
        duration_s=duration_s,
        vad_segments=vad_segments,
        words=[(w.start_s, w.end_s, w.speaker_id) for w in assigned],
    )
    timeline = build_role_timeline(
        segs, role_map, duration_s=duration_s, vad_segments=vad_segments
    )

    if turn_leads:
        add_turn_confidence(timeline, turn_leads)

    totals = speaker_totals(without_overlaps(segs, duration_s))
    speakers = [
        {
            "speaker_id": spk,
            "role": role_map.get(spk, "unknown"),
            "total_speech_s": round(totals.get(spk, 0.0), 3),
        }
        for spk in sorted(role_map.keys())
        if spk not in {"OVERLAP", "UNKNOWN"}
    ]

    example_ids = _pick_example_questions(questions)

    try:
        tz = ZoneInfo("Asia/Kolkata")
        created = datetime.now(tz).isoformat()
    except Exception:
        created = datetime.now(timezone.utc).isoformat()

    metrics_dict = metrics.to_dict()
    if teacher_talk_override_s is not None:
        # The length of all teacher windows together. Windows reach over the edges of a turn,
        # so this is a little too long. It is kept for diagnosis only; every shown figure
        # comes from the timeline, and the parts add up.
        metrics_dict["teacher_talk_s_independent"] = round(float(teacher_talk_override_s), 3)
    # Mentor scoring aliases (keep legacy keys too).
    metrics_dict["teacher_questions"] = metrics.questions_teacher
    metrics_dict["student_questions"] = metrics.questions_student
    metrics_dict["num_students"] = metrics.num_distinct_students
    metrics_dict["longest_teacher_stretch_s"] = metrics.longest_uninterrupted_teacher_s
    metrics_dict["avg_wait_time_s"] = metrics.wait_time_avg_s
    metrics_dict["uncertain_s"] = metrics.uncertain_s

    rtf_val = (
        float(pipeline_realtime_factor)
        if pipeline_realtime_factor is not None
        else (float(realtime_factor) if realtime_factor is not None else 0.0)
    )
    if run_cpu is None:
        run_cpu = platform.processor() or platform.machine() or "cpu"
    if run_ram_gb is None:
        try:
            import psutil

            run_ram_gb = round(psutil.virtual_memory().total / (1024**3), 2)
        except Exception:
            run_ram_gb = 0.0

    result: dict[str, Any] = {
        "$schema_comment": "PROVISIONAL — mentor field aliases + T/S* IDs — BEA-473",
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
                "teacher_confidence": None if role_decision.confidence is None else round(float(role_decision.confidence), 4),
                "teacher_uncertain": None if role_decision.confidence is None else bool(float(role_decision.confidence) < 0.5),
                "words_moved_to_their_sentence": words_moved,
                "question_method": question_method,
                "speaker_count_uncertain": False,
            },
            "realtime_factor": realtime_factor if realtime_factor is not None else 0.0,
            "pipeline_realtime_factor": pipeline_realtime_factor,
            "pipeline_wall_s": pipeline_wall_s,
            "stage_timings_s": stage_timings_s or {},
            "privacy": {"audio_exported": False, "labels_only": True},
        },
        "run": {
            "rtf": round(rtf_val, 4),
            "cpu": run_cpu,
            "ram_gb": float(run_ram_gb),
        },
        "speakers": speakers,
        "metrics": metrics_dict,
        "timeline": timeline,
        "words": [_word_json(w) for w in assigned],
        "questions": [q.to_dict() for q in questions],
        "report_examples": {"example_questions": example_ids},
        "voice_quality": {"voices": voices or {}, "settled_pieces": settled or {}},
    }
    from classroom_analytics.pipeline.participation import build_participation

    result["participation"] = build_participation(result)
    result["accounting"] = talk_account(result)
    speakers_path = out_dir / "speakers.json"
    if speakers_path.is_file():
        try:
            speakers_doc = json.loads(speakers_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            speakers_doc = {}
        result["meta"]["methods"]["speaker_count_uncertain"] = bool(
            speakers_doc.get("speaker_count_uncertain")
        )
        if speakers_doc.get("cluster_quality"):
            result["cluster_quality"] = speakers_doc.get("cluster_quality")
        if speakers_doc.get("embedding_quality"):
            result["embedding_quality"] = speakers_doc.get("embedding_quality")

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
        "metrics": metrics_dict,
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
        "role": w.role if w.role in {"teacher", "student", "unassigned", "unknown"} else "unknown",
        "boundary": w.boundary,
        "assignment_rule": w.assignment_rule,
    }
    if w.boundary and w.overlap_speakers:
        d["overlap_speakers"] = w.overlap_speakers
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
