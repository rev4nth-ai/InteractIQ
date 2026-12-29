"""
Evaluation metrics vs hand labels (DESIGN §10).

Prints / returns:
  DER (with collar), speaker-count error, teacher talk-time error,
  question P/R/F1 for teacher and student, RTF from result meta.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from classroom_analytics.labels_io import (
    GtQuestion,
    GtTurn,
    load_recording_labels,
)
from classroom_analytics.pipeline.teacher_eval import (
    gt_teacher_talk_s,
    map_pred_to_gt,
)
from classroom_analytics.pipeline.timeline import SpeakerSegment


@dataclass
class RolePRF:
    precision: float
    recall: float
    f1: float
    tp: int
    fp: int
    fn: int

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


@dataclass
class EvalReport:
    recording_id: str
    labelled_start_s: float
    labelled_end_s: float
    der: float
    der_components: dict[str, float]
    speaker_count_pred: int
    speaker_count_gt: int
    speaker_count_error: int
    teacher_talk_pred_s: float
    teacher_talk_gt_s: float
    teacher_talk_abs_error_s: float
    teacher_talk_rel_error: float | None
    questions_teacher: RolePRF
    questions_student: RolePRF
    realtime_factor: float | None
    speaker_count_method: str | None
    teacher_rule: str | None
    mapping: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _iou(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = _overlap(a0, a1, b0, b1)
    union = max(a1, b1) - min(a0, b0)
    if union <= 0:
        return 0.0
    return inter / union


def timeline_to_segments(timeline: list[dict[str, Any]]) -> list[SpeakerSegment]:
    segs: list[SpeakerSegment] = []
    for row in timeline:
        role = row.get("role")
        spk = row.get("speaker_id")
        if role == "silence" or spk is None:
            continue
        segs.append(
            SpeakerSegment(
                speaker_id=str(spk),
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
            )
        )
    return segs


def _gt_speech_labels(turns: list[GtTurn]) -> set[str]:
    return {t.label for t in turns if t.label.lower() != "silence"}


# Sentinel for predicted speech whose SPK_* was not assigned a GT label.
# Counts as FA on GT silence and as speaker error on GT speech.
_UNMAPPED = "__UNMAPPED__"


# Timeline ids that mean "speech, but no single speaker claimed". They are never
# counted as a person and never matched to a ground-truth speaker.
NON_SPEAKER_IDS = frozenset({"OVERLAP", "UNKNOWN"})


def compute_der(
    pred_segments: list[SpeakerSegment],
    gt_turns: list[GtTurn],
    *,
    start_s: float,
    end_s: float,
    collar_s: float = 0.25,
    frame_hop_s: float = 0.01,
    ignore_spans: list[tuple[float, float]] | None = None,
) -> tuple[float, dict[str, float]]:
    """
    Simplified frame-based DER-like score with collar around GT boundaries.

    Not NIST ``md-eval`` / pyannote reference DER. Frame hop defaults to 10 ms.
    Frames within ``collar_s`` of any GT turn boundary are ignored, as are frames
    inside ``ignore_spans`` (regions a reviewer marked as overlapping or unknown).
    Predicted speakers with no Hungarian GT assignment still score as speech
    (false alarm on silence; speaker error on GT speech). The same applies to
    predicted ``OVERLAP`` / ``UNKNOWN`` regions.
    """
    mapping = map_pred_to_gt(
        [seg for seg in pred_segments if seg.speaker_id not in NON_SPEAKER_IDS],
        gt_turns,
        start_s=start_s,
        end_s=end_s,
    )

    duration = max(0.0, end_s - start_s)
    n = max(1, int(round(duration / frame_hop_s)))
    times = start_s + np.arange(n) * frame_hop_s

    def frame_range(a: float, b: float) -> tuple[int, int]:
        i0 = int((a - start_s) / frame_hop_s)
        i1 = int((b - start_s) / frame_hop_s)
        return max(0, min(n, i0)), max(0, min(n, i1))

    # Integer label codes per frame: -1 = silence, otherwise one code per GT label.
    codes = {label: i for i, label in enumerate(sorted(_gt_speech_labels(gt_turns)))}
    unmapped_code = len(codes)
    gt_lab = np.full(n, -1, dtype=np.int64)
    boundaries: list[float] = []
    for turn in gt_turns:
        a = max(turn.start_s, start_s)
        b = min(turn.end_s, end_s)
        if b <= a:
            continue
        boundaries.extend([a, b])
        if turn.label in codes:
            i0, i1 = frame_range(a, b)
            gt_lab[i0:i1] = codes[turn.label]

    # Unmapped predicted speakers keep a sentinel code. They are not silence.
    pred_lab = np.full(n, -1, dtype=np.int64)
    for seg in pred_segments:
        a = max(seg.start_s, start_s)
        b = min(seg.end_s, end_s)
        if b <= a:
            continue
        i0, i1 = frame_range(a, b)
        pred_lab[i0:i1] = codes.get(mapping.get(seg.speaker_id, _UNMAPPED), unmapped_code)

    ignore = np.zeros(n, dtype=bool)
    if boundaries:
        edges = np.unique(np.asarray(boundaries, dtype=np.float64))
        right = np.searchsorted(edges, times)
        before = edges[np.clip(right - 1, 0, edges.size - 1)]
        after = edges[np.clip(right, 0, edges.size - 1)]
        ignore = np.minimum(np.abs(times - before), np.abs(times - after)) <= collar_s
    for a, b in ignore_spans or []:
        ignore |= (times >= a) & (times < b)

    scored = ~ignore
    is_speech = gt_lab >= 0
    total_speech = int(np.sum(scored & is_speech))
    miss = int(np.sum(scored & is_speech & (pred_lab < 0)))
    spk_err = int(np.sum(scored & is_speech & (pred_lab >= 0) & (pred_lab != gt_lab)))
    fa = int(np.sum(scored & ~is_speech & (pred_lab >= 0)))

    denom = max(total_speech, 1)
    components = {
        "false_alarm": fa / denom,
        "miss": miss / denom,
        "speaker_error": spk_err / denom,
        "total_gt_speech_frames": float(total_speech),
        "collar_s": collar_s,
    }
    der = (fa + miss + spk_err) / denom
    return der, components


def question_prf(
    pred: list[dict[str, Any]],
    gt: list[GtQuestion],
    *,
    role: str,
    start_s: float,
    end_s: float,
    iou_thresh: float = 0.5,
) -> RolePRF:
    """
    role: 'teacher' matches GT label T; 'student' matches any S*.
    Match if IoU >= thresh OR pred midpoint inside GT interval; each GT used once.
    """
    def role_ok_pred(r: str) -> bool:
        return r == role

    def role_ok_gt(lab: str) -> bool:
        if role == "teacher":
            return lab == "T"
        return lab.startswith("S")

    preds = [
        q
        for q in pred
        if role_ok_pred(str(q.get("asker_role", "")))
        and float(q.get("end_s", 0)) >= start_s
        and float(q.get("start_s", 0)) <= end_s
    ]
    gts = [
        q
        for q in gt
        if role_ok_gt(q.label) and q.end_s >= start_s and q.start_s <= end_s
    ]

    matched_gt: set[int] = set()
    tp = 0
    for pq in preds:
        ps, pe = float(pq["start_s"]), float(pq["end_s"])
        pmid = 0.5 * (ps + pe)
        hit = False
        for gi, gq in enumerate(gts):
            if gi in matched_gt:
                continue
            if _iou(ps, pe, gq.start_s, gq.end_s) >= iou_thresh or (
                gq.start_s <= pmid <= gq.end_s
            ):
                matched_gt.add(gi)
                hit = True
                break
        if hit:
            tp += 1
    fp = len(preds) - tp
    fn = len(gts) - len(matched_gt)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall)
        else 0.0
    )
    return RolePRF(precision=precision, recall=recall, f1=f1, tp=tp, fp=fp, fn=fn)


def evaluate_result(
    result: dict[str, Any],
    *,
    labels_dir: Path,
    collar_s: float = 0.25,
) -> EvalReport:
    meta = result.get("meta") or {}
    recording_id = str(meta.get("recording_id") or "unknown")
    labels_dir = Path(labels_dir)
    gt_meta, gt_turns, gt_questions = load_recording_labels(labels_dir, recording_id)
    start_s, end_s = gt_meta.start_s, gt_meta.end_s

    pred_segments = timeline_to_segments(result.get("timeline") or [])
    # Restrict pred segments to labelled window for count/talk metrics
    clipped = [
        SpeakerSegment(s.speaker_id, max(s.start_s, start_s), min(s.end_s, end_s))
        for s in pred_segments
        if min(s.end_s, end_s) > max(s.start_s, start_s)
    ]

    der, der_comp = compute_der(
        clipped, gt_turns, start_s=start_s, end_s=end_s, collar_s=collar_s
    )
    mapping = map_pred_to_gt(
        [s for s in clipped if s.speaker_id not in NON_SPEAKER_IDS],
        gt_turns,
        start_s=start_s,
        end_s=end_s,
    )

    pred_k = len({s.speaker_id for s in clipped} - NON_SPEAKER_IDS)
    gt_k = len(_gt_speech_labels(gt_turns))

    # Teacher talk from roles
    teacher_ids = {
        sp.get("speaker_id")
        for sp in (result.get("speakers") or [])
        if sp.get("role") == "teacher"
    }
    teacher_pred = 0.0
    for seg in clipped:
        if seg.speaker_id in teacher_ids:
            teacher_pred += max(0.0, seg.end_s - seg.start_s)
    # Also use metrics if present and labelled range is full file
    metrics = result.get("metrics") or {}
    if abs(start_s) < 1e-6 and abs(end_s - float(meta.get("duration_s") or end_s)) < 1.0:
        if "teacher_talk_s" in metrics:
            teacher_pred = float(metrics["teacher_talk_s"])

    teacher_gt = gt_teacher_talk_s(gt_turns, start_s=start_s, end_s=end_s)
    abs_err = abs(teacher_pred - teacher_gt)
    rel_err = (abs_err / teacher_gt) if teacher_gt > 0 else None

    q_t = question_prf(
        result.get("questions") or [],
        gt_questions,
        role="teacher",
        start_s=start_s,
        end_s=end_s,
    )
    q_s = question_prf(
        result.get("questions") or [],
        gt_questions,
        role="student",
        start_s=start_s,
        end_s=end_s,
    )

    methods = meta.get("methods") or {}
    return EvalReport(
        recording_id=recording_id,
        labelled_start_s=start_s,
        labelled_end_s=end_s,
        der=der,
        der_components=der_comp,
        speaker_count_pred=pred_k,
        speaker_count_gt=gt_k,
        speaker_count_error=pred_k - gt_k,
        teacher_talk_pred_s=teacher_pred,
        teacher_talk_gt_s=teacher_gt,
        teacher_talk_abs_error_s=abs_err,
        teacher_talk_rel_error=rel_err,
        questions_teacher=q_t,
        questions_student=q_s,
        realtime_factor=meta.get("realtime_factor"),
        speaker_count_method=methods.get("speaker_count"),
        teacher_rule=methods.get("teacher_rule"),
        mapping=mapping,
    )


def format_report_text(report: EvalReport) -> str:
    r = report
    lines = [
        f"Recording: {r.recording_id}",
        f"Labelled range: {r.labelled_start_s:.2f}s – {r.labelled_end_s:.2f}s",
        f"DER: {r.der:.4f}  (FA={r.der_components['false_alarm']:.4f} "
        f"MISS={r.der_components['miss']:.4f} "
        f"SPKERR={r.der_components['speaker_error']:.4f}, collar={r.der_components['collar_s']}s)",
        f"Speaker count: pred={r.speaker_count_pred} gt={r.speaker_count_gt} "
        f"error={r.speaker_count_error:+d}  method={r.speaker_count_method}",
        f"Teacher talk-time: pred={r.teacher_talk_pred_s:.2f}s gt={r.teacher_talk_gt_s:.2f}s "
        f"|err|={r.teacher_talk_abs_error_s:.2f}s "
        f"rel={r.teacher_talk_rel_error if r.teacher_talk_rel_error is not None else 'n/a'}",
        f"Questions teacher: P={r.questions_teacher.precision:.3f} "
        f"R={r.questions_teacher.recall:.3f} F1={r.questions_teacher.f1:.3f} "
        f"(tp={r.questions_teacher.tp} fp={r.questions_teacher.fp} fn={r.questions_teacher.fn})",
        f"Questions student: P={r.questions_student.precision:.3f} "
        f"R={r.questions_student.recall:.3f} F1={r.questions_student.f1:.3f} "
        f"(tp={r.questions_student.tp} fp={r.questions_student.fp} fn={r.questions_student.fn})",
        f"RTF: {r.realtime_factor}",
        f"Teacher rule: {r.teacher_rule}",
        f"Pred→GT mapping: {r.mapping}",
    ]
    return "\n".join(lines)


def write_results_tables(report: EvalReport, out_dir: Path) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = report.recording_id
    json_path = out_dir / f"{rid}_eval.json"
    md_path = out_dir / f"{rid}_eval.md"
    json_path.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")

    md = f"""# Eval results — `{rid}`

| Metric | Value |
| --- | ---: |
| DER | {report.der:.4f} |
| Speaker count pred / gt / error | {report.speaker_count_pred} / {report.speaker_count_gt} / {report.speaker_count_error:+d} |
| Teacher talk abs error (s) | {report.teacher_talk_abs_error_s:.3f} |
| Question F1 (teacher) | {report.questions_teacher.f1:.3f} |
| Question F1 (student) | {report.questions_student.f1:.3f} |
| RTF | {report.realtime_factor} |
| Speaker-count method (A1) | {report.speaker_count_method} |
| Teacher rule (A2) | {report.teacher_rule} |

Labelled range: {report.labelled_start_s:.2f}s – {report.labelled_end_s:.2f}s

## DER components

| Component | Value |
| --- | ---: |
| False alarm | {report.der_components['false_alarm']:.4f} |
| Miss | {report.der_components['miss']:.4f} |
| Speaker error | {report.der_components['speaker_error']:.4f} |
| Collar (s) | {report.der_components['collar_s']} |
"""
    md_path.write_text(md, encoding="utf-8")
    return json_path, md_path
