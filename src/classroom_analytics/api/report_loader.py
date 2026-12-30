"""Load one session's report with intelligence, review state, and evaluation."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

from classroom_analytics.api import review_store, sessions
from classroom_analytics.pipeline.accounting import talk_account
from classroom_analytics.pipeline.question_kinds import kind_of, purpose_of
from classroom_analytics.pipeline.role_metrics import recount
from classroom_analytics.pipeline.turns import is_counted_question

_SUMMARIES: OrderedDict[str, tuple[Any, dict]] = OrderedDict()
_KEPT_FIELDS = ("start_s", "end_s", "duration_s", "role", "text")


def load_session_summary(session: dict) -> dict:
    """
    What the classroom page needs from one report: its numbers and its spoken turns.

    A class can have hundreds of sessions, so summaries are kept in memory until a file of
    the report or the session's lesson plan changes.
    """
    from classroom_analytics.pipeline.teacher_insights import session_point

    session_id = session["session_id"]
    folder = sessions.analysis_dir(session_id)
    files = [folder / name for name in ("result.json", review_store.AUTOMATED, review_store.CORRECTIONS, "lesson_meaning.json")]
    state = ([f.stat().st_mtime_ns if f.is_file() else 0 for f in files], session.get("updated_at"))
    kept = _SUMMARIES.get(session_id)
    if kept is None or kept[0] != state:
        result = load_report_result(session_id)
        segments = (result.get("lesson_analytics") or {}).get("segments") or []
        kept = (state, {"point": session_point(session, result), "segments": [{k: s.get(k) for k in _KEPT_FIELDS} for s in segments]})
        _SUMMARIES[session_id] = kept
        while len(_SUMMARIES) > 1000:
            _SUMMARIES.popitem(last=False)
    return kept[1]


def describe_question(question: dict) -> dict:
    """Add what a question asks for and what it is for. A reviewer's choice is kept."""
    text, kind = str(question.get("text") or ""), str(question.get("question_type") or "")
    described = dict(question)
    if is_counted_question(kind):
        described["kind"] = kind_of(text)
    if question.get("purpose_by") != "reviewer":
        described["purpose"] = purpose_of(text, str(question.get("asker_role") or ""), kind)
    return described


def load_report_result(session_id: str) -> dict:
    from classroom_analytics.api.worker import refresh_intelligence

    result = review_store.load_current(session_id)
    if not talk_account(result)["consistent"]:
        result = recount(result)  # reports from before all sections shared one account
    result["questions"] = [describe_question(question) for question in result.get("questions") or []]
    # Always rebuilt: it takes a fraction of a second, follows corrections and a changed
    # lesson plan, and gives older reports the current definitions. Stored files stay as they are.
    result = refresh_intelligence(session_id, result)
    result.setdefault("video_analytics", {"enabled": False, "status": "skipped"})
    folder = sessions.analysis_dir(session_id)
    gt_path = folder / "ground_truth.json"
    result["human_verification"] = {
        "status": "unverified",
        "ground_truth_present": gt_path.is_file(),
        "original_predictions_preserved": (folder / "result.json").is_file(),
    }
    if gt_path.is_file():
        from classroom_analytics.ground_truth import load_ground_truth
        from classroom_analytics.pipeline.accuracy_eval import evaluate_ground_truth

        ground_truth = load_ground_truth(gt_path)
        result["ground_truth"] = {
            "review_status": ground_truth.get("review_status"),
            "annotator": ground_truth.get("annotator"),
            "annotation_version": ground_truth.get("annotation_version"),
            "turn_count": len(ground_truth.get("turns") or []),
        }
        result["human_verification"]["status"] = ground_truth.get("review_status") or "draft"
        # Accuracy describes the automated system. Scoring the corrected copy
        # would credit the reviewer's own edits to the model.
        result["evaluation"] = evaluate_ground_truth(review_store.load_automated(session_id), ground_truth)
    else:
        result["evaluation"] = {
            "available": False,
            "reason": "No verified ground truth is stored for this session. Accuracy percentages are withheld.",
        }
    return result
