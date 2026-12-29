"""Ground-truth accuracy evaluation.

Scores are computed only when verified annotations exist. Predicted anonymous
IDs are aligned to ground-truth IDs by maximum-overlap assignment.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from classroom_analytics.ground_truth import draft_from_prediction, validate_ground_truth
from classroom_analytics.labels_io import GtQuestion, GtTurn
from classroom_analytics.pipeline.eval_metrics import compute_der, question_prf
from classroom_analytics.pipeline.teacher_eval import map_pred_to_gt
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.transcript_eval import Reference, RefWord, align, normalize, score_transcript
from classroom_analytics.pipeline.turns import is_counted_question


def _is_single_speaker(row: dict[str, Any]) -> bool:
    speaker = str(row.get("speaker_id") or row.get("speaker_label") or "UNKNOWN")
    return speaker not in {"OVERLAP", "UNKNOWN"}


def _turns_from_ground_truth(doc: dict[str, Any]) -> list[GtTurn]:
    return [
        GtTurn(float(row["start_s"]), float(row["end_s"]), str(row.get("speaker_id") or row.get("speaker_label")))
        for row in doc.get("turns") or []
        if _is_single_speaker(row)
    ]


def _unscored_spans(doc: dict[str, Any]) -> list[tuple[float, float]]:
    """Overlap and unknown regions. No single speaker is correct there, so DER skips them."""
    return [
        (float(row["start_s"]), float(row["end_s"]))
        for row in doc.get("turns") or []
        if not _is_single_speaker(row)
    ]


def _turn_keys(rows: list[dict[str, Any]]) -> list[tuple[float, float, str]]:
    return [
        (round(float(row["start_s"]), 2), round(float(row["end_s"]), 2), str(row.get("speaker_id") or row.get("speaker_label")))
        for row in rows
    ]


def _unchanged_share(result: dict[str, Any], doc: dict[str, Any]) -> tuple[float, bool]:
    """How many annotated turns are still exactly the automated ones, and whether all are."""
    kept = {key for key in _turn_keys(doc.get("turns") or []) if key[2] != "silence"}
    automated = {key for key in _turn_keys(draft_from_prediction(result)["turns"]) if key[2] != "silence"}
    return (len(kept & automated) / len(kept) if kept else 0.0), kept == automated


def _pred_segments(result: dict[str, Any]) -> list[SpeakerSegment]:
    return [
        SpeakerSegment(str(row.get("speaker_id") or "UNKNOWN"), float(row["start_s"]), float(row["end_s"]))
        for row in result.get("timeline") or []
        if row.get("role") != "silence"
    ]


def word_error_rate(reference: list[str], hypothesis: list[str]) -> dict[str, float | int]:
    """Case, punctuation, and fillers are ignored, as in the transcript scorer."""
    ref = [token for word in reference for token in normalize(word)]
    hyp = [token for word in hypothesis for token in normalize(word)]
    pairs = align(ref, hyp)
    delete = sum(1 for _, j in pairs if j is None)
    insert = sum(1 for i, _ in pairs if i is None)
    sub = sum(1 for i, j in pairs if i is not None and j is not None and ref[i] != hyp[j])
    return {
        "wer": (sub + delete + insert) / max(len(ref), 1),
        "substitutions": sub,
        "deletions": delete,
        "insertions": insert,
        "reference_words": len(ref),
    }


def _prf(tp: int, fp: int, fn: int) -> dict[str, float | int]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}


def _shared_s(a: dict[str, Any], b: dict[str, Any]) -> float:
    return min(float(a.get("end_s") or 0), float(b.get("end_s") or 0)) - max(float(a.get("start_s") or 0), float(b.get("start_s") or 0))


def _lesson_scores(pred: list[dict[str, Any]], gold: list[dict[str, Any]]) -> dict[str, Any]:
    labels = ("on_topic", "related", "off_topic", "unclear")
    scores: dict[str, Any] = {}
    for label in labels:
        tp = fp = fn = 0
        for g in gold:
            g_label = str(g.get("label") or "")
            match = max(pred, key=lambda p: _shared_s(p, g), default=None)
            p_label = str(match.get("label") or "") if match and _shared_s(match, g) > 0 else ""
            if g_label == label and p_label == label:
                tp += 1
            elif g_label != label and p_label == label:
                fp += 1
            elif g_label == label and p_label != label:
                fn += 1
        scores[label] = _prf(tp, fp, fn)
    covered_gold = {str(item).casefold() for row in gold for item in (row.get("concepts") or [])}
    covered_pred = {str(item).casefold() for row in pred for item in (row.get("matched_concepts") or [])}
    agreement = (
        len(covered_gold & covered_pred) / len(covered_gold) if covered_gold else None
    )
    scores["concept_coverage_agreement"] = agreement
    return scores


HOP_S = 0.01
SHORT_TURN_S = 2.0
ROLE_NAMES = ("silence", "teacher", "student", "unassigned")


def _role_of(speaker: str, doc: dict[str, Any]) -> str:
    known = {str(s.get("speaker_id")): s.get("role") for s in doc.get("speakers") or [] if isinstance(s, dict)}
    if known.get(speaker) in {"teacher", "student"}:
        return str(known[speaker])
    return "teacher" if speaker.startswith("T") else "student"


def _role_scores(result: dict[str, Any], doc: dict[str, Any], start_s: float, end_s: float) -> dict[str, Any]:
    """Seconds that a person labelled teacher, student, or silence, against what the system said."""
    frames = max(1, round((end_s - start_s) / HOP_S))

    def paint(array: np.ndarray, row: dict[str, Any], code: int) -> slice:
        i0, i1 = (int(np.clip(round((float(row[k]) - start_s) / HOP_S), 0, frames)) for k in ("start_s", "end_s"))
        array[i0:i1] = code
        return slice(i0, i1)

    predicted = np.zeros(frames, dtype=np.int8)
    for row in result.get("timeline") or []:
        if row.get("role") != "silence":
            paint(predicted, row, {"teacher": 1, "student": 2}.get(str(row.get("role")), 3))
    truth = np.zeros(frames, dtype=np.int8)
    turns = []
    for row in doc.get("turns") or []:
        if not _is_single_speaker(row):
            paint(truth, row, -1)
        elif _speaker(row) != "silence":
            role = _role_of(_speaker(row), doc)
            turns.append((role, float(row["end_s"]) - float(row["start_s"]), paint(truth, row, 1 if role == "teacher" else 2)))

    table = {
        ROLE_NAMES[t]: {ROLE_NAMES[p]: round(float(((truth == t) & (predicted == p)).sum()) * HOP_S, 2) for p in range(4)} for t in range(3)
    }
    scores: dict[str, Any] = {"seconds": table}
    for code, role in ((1, "teacher"), (2, "student")):
        said, called = (truth == code).sum(), ((predicted == code) & (truth >= 0)).sum()
        right = ((truth == code) & (predicted == code)).sum()
        scores[role] = {
            "found": round(float(right / said), 4) if said else None,
            "correct_when_named": round(float(right / called), 4) if called else None,
        }
        # A two-second "yes, because it's heavier" is easy to lose and matters most.
        short = [span for r, length, span in turns if r == role and length <= SHORT_TURN_S and span.stop > span.start]
        scores[role]["short_turns"] = {
            "count": len(short),
            "heard": sum(bool((predicted[span] > 0).mean() >= 0.5) for span in short),
            "right_role": sum(bool((predicted[span] == code).mean() >= 0.5) for span in short),
        }
    scores["talk_s"] = {
        role: {"annotated": round(float((truth == code).sum()) * HOP_S, 2), "predicted": round(float(((predicted == code) & (truth >= 0)).sum()) * HOP_S, 2)}
        for code, role in enumerate(ROLE_NAMES[:3])
    }
    return scores


def _speaker(row: dict[str, Any]) -> str:
    return str(row.get("speaker_id") or row.get("speaker_label") or "UNKNOWN")


def _word_scores(result: dict[str, Any], doc: dict[str, Any], start_s: float, end_s: float) -> dict[str, Any]:
    """Compare the transcript a person corrected with the recognised words, speaker by speaker."""
    reference = Reference()
    skipped = []
    for row in doc.get("turns") or []:
        speaker = _speaker(row)
        if speaker == "silence" or float(row["end_s"]) <= start_s or float(row["start_s"]) >= end_s:
            continue
        if not _is_single_speaker(row) or row.get("unintelligible"):
            skipped.append((float(row["start_s"]), float(row["end_s"])))
            continue
        reference.turn_speakers.append(speaker)
        reference.roles[speaker] = _role_of(speaker, doc)
        turn = len(reference.turn_speakers) - 1
        reference.words.extend(RefWord(token, speaker, turn, turn) for token in normalize(str(row.get("transcript") or "")))
    words = []
    for word in result.get("words") or []:
        middle = 0.5 * (float(word.get("start_s") or 0) + float(word.get("end_s") or word.get("start_s") or 0))
        if start_s <= middle < end_s and not any(a <= middle < b for a, b in skipped):
            words.append(word)
    scores = score_transcript({"words": words}, reference)
    return {key: scores[key] for key in ("transcription", "speakers", "student_turns")}


def evaluate_ground_truth(result: dict[str, Any], ground_truth: dict[str, Any]) -> dict[str, Any]:
    doc = validate_ground_truth(ground_truth)
    if doc.get("review_status") != "verified":
        return {
            "available": False,
            "reason": "Ground truth is present but not marked verified. Accuracy percentages are withheld.",
            "review_status": doc.get("review_status"),
        }

    def unavailable(reason: str) -> dict[str, Any]:
        return {"available": False, "reason": reason, "review_status": doc.get("review_status")}

    gt_turns = _turns_from_ground_truth(doc)
    pred = _pred_segments(result)
    start_s, end_s = float(doc["scope_start_s"]), float(doc["scope_end_s"])
    if not any(turn.label.lower() != "silence" for turn in gt_turns):
        return unavailable("The verified annotation has no single-speaker turns, so accuracy cannot be scored.")
    unscored = _unscored_spans(doc)
    der, components = compute_der(pred, gt_turns, start_s=start_s, end_s=end_s, ignore_spans=unscored)
    if components["total_gt_speech_frames"] < 100:
        return unavailable("Less than one second of annotated speech lies away from turn edges, so accuracy cannot be scored.")

    warnings = []
    unchanged, identical = _unchanged_share(result, doc)
    if identical:
        warnings.append(
            "This annotation is identical to the automated prediction. The scores show agreement with a copy "
            "of the prediction, not independent accuracy."
        )
    elif doc.get("started_from") == "prediction":
        warnings.append(
            f"The annotator started from the automated result, and {unchanged:.0%} of the turns are unchanged. "
            "Missed speech and small timing errors may be under-counted."
        )
    if end_s - start_s < float(doc["duration_s"]) - 1:
        warnings.append(f"Only the part from {start_s:.0f} s to {end_s:.0f} s was annotated and scored.")

    mapping = map_pred_to_gt([s for s in pred if s.speaker_id not in {"OVERLAP", "UNKNOWN"}], gt_turns, start_s=start_s, end_s=end_s)
    heard = 1.0 - components["miss"]
    inside = [s for s in pred if s.start_s < end_s and s.end_s > start_s and s.speaker_id not in {"OVERLAP", "UNKNOWN"}]
    gt_speakers = {t.label for t in gt_turns if t.label.lower() != "silence" and t.start_s < end_s and t.end_s > start_s}
    pred_speakers = {s.speaker_id for s in inside}

    def clipped(rows: list[Any]) -> float:
        return sum(max(0.0, min(r.end_s, end_s) - max(r.start_s, start_s)) for r in rows)

    per_speaker = {}
    for gt_id in sorted(gt_speakers):
        pred_s = clipped([seg for seg in inside if mapping.get(seg.speaker_id) == gt_id])
        gt_s = clipped([turn for turn in gt_turns if turn.label == gt_id])
        per_speaker[gt_id] = {"predicted_s": round(pred_s, 3), "ground_truth_s": round(gt_s, 3), "abs_error_s": round(abs(pred_s - gt_s), 3)}
    roles = _role_scores(result, doc, start_s, end_s)
    talk_errors = {role: abs(row["predicted"] - row["annotated"]) for role, row in roles["talk_s"].items()}

    # A question copied from the prediction and never looked at says nothing about accuracy.
    reviewed = [q for q in doc.get("questions") or [] if str(q.get("question_status") or "question") != "predicted"]
    questions: dict[str, Any] = {"available": False, "reason": "The annotator did not review the questions."}
    if reviewed or doc.get("questions_reviewed"):
        confirmed = [
            GtQuestion(
                float(q.get("start_s") or 0),
                float(q.get("end_s") or q.get("start_s") or 0) + 0.01,
                "T" if _role_of(str(q.get("speaker_id") or "S1"), doc) == "teacher" else "S1",
                str(q.get("text") or ""),
            )
            for q in reviewed
            if str(q.get("question_status") or "question") != "not_question"
        ]
        asked = [q for q in result.get("questions") or [] if is_counted_question(q.get("question_type"))]
        by_role = {role: question_prf(asked, confirmed, role=role, start_s=start_s, end_s=end_s).to_dict() for role in ("teacher", "student")}
        questions = {"available": True, **by_role}

    words = None
    transcription = None
    if doc.get("words"):
        transcription = word_error_rate(
            [str(w.get("text") or "") for w in doc["words"]], [str(w.get("text") or "") for w in result.get("words") or []]
        )
    elif doc.get("transcripts_reviewed"):
        words = _word_scores(result, doc, start_s, end_s)
        transcription = words["transcription"]

    lesson = None
    if doc.get("lesson_segments"):
        lesson = _lesson_scores(list((result.get("lesson_analytics") or {}).get("segments") or []), list(doc.get("lesson_segments") or []))

    return {
        "available": True,
        "scored_result": "automated_predictions",
        "warnings": warnings,
        "scope": {"start_s": start_s, "end_s": end_s},
        "unscored_overlap_or_unknown_s": round(sum(b - a for a, b in unscored), 3),
        "methodology": {
            "scored_result": "automated predictions before any reviewer correction",
            "speaker_mapping": "maximum temporal overlap assignment",
            "der": "share of annotated speech time that is wrong, 0.25 s around each turn edge excluded; overlap and unknown turns are not scored",
            "wer": "word edits against text a person corrected; case, punctuation, and fillers are ignored",
            "unverified": "draft annotations are not scored",
        },
        "diarization": {
            "der": der,
            "miss": components["miss"],
            "false_alarm": components["false_alarm"],
            "speaker_confusion": components["speaker_error"],
            # Of the speech that was heard, the share of time given to the right person.
            "speaker_attribution_accuracy": 1.0 - components["speaker_error"] / heard if heard > 0 else None,
            "speaker_count_pred": len(pred_speakers),
            "speaker_count_gt": len(gt_speakers),
            "speaker_count_correct": len(pred_speakers) == len(gt_speakers),
            "mapping": mapping,
        },
        "roles": roles,
        "transcription": transcription,
        "words": words,
        "questions": questions,
        "talk_time": {
            "teacher_abs_error_s": round(talk_errors["teacher"], 3),
            "student_abs_error_s": round(talk_errors["student"], 3),
            "silence_abs_error_s": round(talk_errors["silence"], 3),
            "per_speaker": per_speaker,
        },
        "lesson": lesson,
    }
