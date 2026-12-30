"""P3 orchestration: teacher identification + optional label eval / A2 ablation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from classroom_analytics.labels_io import load_recording_labels
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.teacher import TeacherDecision, TeacherRule, identify_teacher
from classroom_analytics.pipeline.teacher_eval import (
    TeacherEvalResult,
    ablation_a2_table,
    evaluate_teacher_rule,
)
from classroom_analytics.pipeline.timeline import SpeakerSegment, build_timeline, speaker_id_for_label
from classroom_analytics.pipeline.voice_turns import GROUP_ID, UNCLEAR_ID, describe_voices, settle_leftovers
from classroom_analytics.pipeline.windows import SpeechWindow


@dataclass
class P3Artifacts:
    recording_id: str
    out_dir: Path
    decision: TeacherDecision
    eval_results: list[TeacherEvalResult] | None

    @property
    def roles_path(self) -> Path:
        return self.out_dir / "roles.json"

    @property
    def summary_path(self) -> Path:
        return self.out_dir / "p3_summary.json"

    @property
    def ablation_path(self) -> Path:
        return self.out_dir / "teacher_ablation_a2.json"


def load_words_jsonl(path: Path) -> list[Word]:
    words: list[Word] = []
    if not path.is_file():
        return words
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        words.append(
            Word(
                text=str(row["text"]),
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                language=str(row.get("language") or "en"),
            )
        )
    return words


def load_timeline_json(path: Path) -> list[SpeakerSegment]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    segs: list[SpeakerSegment] = []
    for row in doc.get("segments") or []:
        segs.append(
            SpeakerSegment(
                speaker_id=str(row["speaker_id"]),
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
            )
        )
    return segs


def run_p3(
    segments: list[SpeakerSegment],
    out_dir: Path,
    *,
    recording_id: str,
    words: list[Word] | None = None,
    teacher_rule: TeacherRule = "T1+T2",
    labels_dir: Path | None = None,
    run_ablation_a2: bool = True,
) -> P3Artifacts:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    decision = identify_teacher(segments, words, rule=teacher_rule)

    eval_results: list[TeacherEvalResult] | None = None
    if labels_dir is not None:
        labels_dir = Path(labels_dir)
        meta_path = labels_dir / f"{recording_id}.meta.json"
        turns_path = labels_dir / f"{recording_id}.turns.jsonl"
        if meta_path.is_file() and turns_path.is_file():
            meta, turns, _questions = load_recording_labels(labels_dir, recording_id)
            if run_ablation_a2:
                eval_results = ablation_a2_table(
                    segments,
                    turns,
                    start_s=meta.start_s,
                    end_s=meta.end_s,
                    words=words,
                )
            else:
                eval_results = [
                    evaluate_teacher_rule(
                        segments,
                        turns,
                        start_s=meta.start_s,
                        end_s=meta.end_s,
                        words=words,
                        rule=teacher_rule,
                    )
                ]

    art = P3Artifacts(
        recording_id=recording_id,
        out_dir=out_dir,
        decision=decision,
        eval_results=eval_results,
    )
    _write_artifacts(art)
    return art


@dataclass
class SettledVoices:
    """The timeline after short pieces of unclear origin were judged, and what is known about each voice."""

    segments: list[SpeakerSegment]
    decision: TeacherDecision
    info: dict[str, Any]
    voices: dict[str, dict[str, Any]]
    leads: list[tuple[float, float, float]] = field(default_factory=list)


def settle_voices(
    embeddings: np.ndarray | None,
    windows: list[SpeechWindow],
    labels: np.ndarray,
    segments: list[SpeakerSegment],
    decision: TeacherDecision,
    *,
    duration_s: float,
) -> SettledVoices:
    """Judge the pieces of groups that are nobody's voice. This needs to know who the teacher is."""
    labels = np.asarray(labels, dtype=np.int64)
    teacher = next((int(k) for k in set(labels.tolist()) if k >= 0 and speaker_id_for_label(int(k)) == decision.teacher_speaker_id), None)
    if embeddings is None or teacher is None or len(windows) != len(labels):
        return SettledVoices(segments, decision, {"groups": 0}, {})
    starts = np.asarray([w.start_s for w in windows], dtype=np.float64)
    settled = settle_leftovers(embeddings, labels, starts, teacher)
    names = {settled.group: GROUP_ID, settled.unclear: UNCLEAR_ID}
    # Pieces of nobody's voice are not a voice to compare with.
    people = np.where(settled.labels >= settled.group, -1, settled.labels)
    voices = {
        speaker_id_for_label(k): {**row, "nearest_voice": None if row["nearest_voice"] is None else speaker_id_for_label(row["nearest_voice"])}
        for k, row in describe_voices(embeddings, people, starts).items()
    }
    leads = [(windows[a].start_s, windows[b].end_s, lead) for a, b, lead in settled.leads]
    if np.array_equal(settled.labels, labels):
        return SettledVoices(segments, decision, settled.info, voices, leads)
    renamed = {speaker_id_for_label(k): name for k, name in names.items()}
    timeline = [
        SpeakerSegment(renamed.get(s.speaker_id, s.speaker_id), s.start_s, s.end_s)
        for s in build_timeline(windows, settled.labels, duration_s=duration_s, merge_gap_s=0.45)
    ]
    present = {s.speaker_id for s in timeline}
    roles = {spk: role for spk, role in decision.role_map.items() if spk in present}
    roles.update({spk: role for spk, role in ((GROUP_ID, "student"), (UNCLEAR_ID, "unknown")) if spk in present})
    return SettledVoices(timeline, replace(decision, role_map=roles), settled.info, voices, leads)


def _write_artifacts(art: P3Artifacts) -> None:
    d = art.decision
    roles_doc: dict[str, Any] = {
        "recording_id": art.recording_id,
        "teacher_speaker_id": d.teacher_speaker_id,
        "teacher_rule": d.rule,
        "role_map": d.role_map,
        "scores_t1": d.scores_t1,
        "scores_t2": d.scores_t2,
        "evidence": d.evidence,
        "confidence": getattr(d, "confidence", 1.0),
        "note": (
            "Teacher chosen by evidence-based T1/T2 rules — not untested "
            "'biggest cluster' alone. Ablation A2 compares T1 vs T2 vs T1+T2. "
            "Tiny residual clusters may be role=unassigned (Phase 10)."
        ),
    }
    art.roles_path.write_text(json.dumps(roles_doc, indent=2), encoding="utf-8")

    summary: dict[str, Any] = {
        "phase": "P3",
        "recording_id": art.recording_id,
        "teacher_speaker_id": d.teacher_speaker_id,
        "teacher_rule": d.rule,
        "num_speakers": len(d.role_map),
        "artifacts": {"roles": art.roles_path.name},
    }

    if art.eval_results is not None:
        rows = []
        for ev in art.eval_results:
            rows.append(
                {
                    "rule": ev.rule,
                    "teacher_correct": ev.teacher_correct,
                    "predicted_teacher": ev.predicted_teacher,
                    "gt_teacher_mapped_spk": ev.gt_teacher_mapped_spk,
                    "mapping": ev.mapping,
                    "teacher_talk_pred_s": round(ev.teacher_talk_pred_s, 3),
                    "teacher_talk_gt_s": round(ev.teacher_talk_gt_s, 3),
                    "teacher_talk_abs_error_s": round(ev.teacher_talk_abs_error_s, 3),
                }
            )
        art.ablation_path.write_text(json.dumps({"ablation": "A2", "results": rows}, indent=2), encoding="utf-8")
        summary["ablation_a2"] = art.ablation_path.name
        summary["eval"] = rows

    art.summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
