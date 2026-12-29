"""Human ground-truth annotations, stored separately from automated predictions."""

from __future__ import annotations

import json
import math
import re
import uuid
from pathlib import Path
from typing import Any

from classroom_analytics.files import swap_in
from classroom_analytics.pipeline.turns import text_of, words_by_turn

SPEAKER_RE = re.compile(r"^(T\d*|S\d+|OVERLAP|UNKNOWN|silence)$")
REVIEW_STATUSES = {"draft", "in_review", "verified"}
VERSION = "2.0"


class GroundTruthError(ValueError):
    """Raised when a ground-truth document is incomplete or inconsistent."""


def empty_ground_truth(recording_id: str, duration_s: float) -> dict[str, Any]:
    return {
        "recording_id": recording_id,
        "duration_s": float(duration_s),
        "annotation_version": VERSION,
        "started_from": "blank",
        "scope_start_s": 0.0,
        "scope_end_s": float(duration_s),
        "transcripts_reviewed": False,
        "questions_reviewed": False,
        "annotator": "",
        "review_status": "draft",
        "speakers": [{"speaker_id": "T", "role": "teacher"}],
        "turns": [],
        "words": [],
        "questions": [],
        "lesson_segments": [],
        "notes": "Ground truth is stored separately from automated result.json.",
    }


def _seconds(value: Any, what: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = math.nan
    if not math.isfinite(number):
        raise GroundTruthError(f"{what} must be a number of seconds.")
    return number


def _turn_speaker(turn: dict[str, Any]) -> str:
    return str(turn.get("speaker_id") or turn.get("speaker_label") or "")


def validate_ground_truth(doc: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise GroundTruthError("Ground truth must be a JSON object.")
    recording_id = str(doc.get("recording_id") or "").strip()
    if not recording_id:
        raise GroundTruthError("recording_id is required.")
    duration = _seconds(doc.get("duration_s") or 0, "duration_s")
    if duration <= 0:
        raise GroundTruthError("duration_s must be positive.")
    status = str(doc.get("review_status") or "draft")
    if status not in REVIEW_STATUSES:
        raise GroundTruthError("review_status must be draft, in_review, or verified.")
    turns = list(doc.get("turns") or [])
    if not all(isinstance(turn, dict) for turn in turns):
        raise GroundTruthError("Each turn must be an object with start_s, end_s, and speaker_id.")
    detailed = str(doc.get("annotation_version") or "1.0") >= "2"
    if detailed:
        turns.sort(key=lambda turn: _seconds(turn.get("start_s"), "start_s"))
    previous_end = 0.0
    for index, turn in enumerate(turns):
        start = _seconds(turn.get("start_s"), f"turns[{index}] start_s")
        end = _seconds(turn.get("end_s"), f"turns[{index}] end_s")
        speaker = str(turn.get("speaker_id") or turn.get("speaker_label") or "")
        if end <= start or start < 0:
            raise GroundTruthError(f"turns[{index}] has an invalid time range.")
        if end - duration > 0.05:
            raise GroundTruthError(f"turns[{index}] ends after the recording duration.")
        if not SPEAKER_RE.match(speaker):
            raise GroundTruthError(f"turns[{index}] speaker_id must be T, S#, OVERLAP, UNKNOWN, or silence.")
        if detailed and start < previous_end - 0.05:
            raise GroundTruthError(
                f"The turn at {start:.1f} s starts before the previous one ends. Use OVERLAP where two people speak at once."
            )
        previous_end = max(previous_end, end)
    scope = (_seconds(doc.get("scope_start_s") or 0, "scope_start_s"), _seconds(doc.get("scope_end_s") or duration, "scope_end_s"))
    if not 0 <= scope[0] < scope[1] <= duration + 0.05:
        raise GroundTruthError("The annotated part must lie inside the recording.")
    for index, question in enumerate(doc.get("questions") or []):
        _seconds((question if isinstance(question, dict) else {}).get("start_s"), f"questions[{index}] start_s")
    if status == "verified":
        if not str(doc.get("annotator") or "").strip():
            raise GroundTruthError("Verified ground truth needs an annotator name or initials.")
        if not any(_turn_speaker(turn) not in {"silence", "OVERLAP", "UNKNOWN"} for turn in turns):
            raise GroundTruthError("Verified ground truth needs at least one turn with an identified speaker.")
    cleaned = dict(doc)
    cleaned["recording_id"] = recording_id
    cleaned["duration_s"] = duration
    cleaned["review_status"] = status
    cleaned["scope_start_s"], cleaned["scope_end_s"] = scope
    cleaned["annotation_version"] = str(doc.get("annotation_version") or "1.0")
    cleaned["turns"] = turns
    cleaned.setdefault("words", [])
    cleaned.setdefault("questions", [])
    cleaned.setdefault("lesson_segments", [])
    cleaned.setdefault("speakers", [])
    return cleaned


def load_ground_truth(path: Path) -> dict[str, Any]:
    return validate_ground_truth(json.loads(Path(path).read_text(encoding="utf-8")))


def save_ground_truth(path: Path, doc: dict[str, Any]) -> dict[str, Any]:
    cleaned = validate_ground_truth(doc)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("review_status") == "verified" and old != cleaned:
            # Verified work is never lost, even if a later save is a mistake.
            number = sum(1 for _ in path.parent.glob(f"{path.stem}.verified-*.json")) + 1
            path.replace(path.with_name(f"{path.stem}.verified-{number}.json"))
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")
    swap_in(temporary, path)
    return cleaned


def draft_from_prediction(result: dict[str, Any], *, annotator: str = "") -> dict[str, Any]:
    """Create a review draft from a prediction. The draft is not verified ground truth."""
    meta = result.get("meta") or {}
    duration = float(meta.get("duration_s") or 0)
    recording_id = str(meta.get("recording_id") or "unknown")
    draft = empty_ground_truth(recording_id, duration or 1.0)
    draft["annotator"] = annotator
    draft["review_status"] = "draft"
    draft["started_from"] = "prediction"
    speakers = []
    for row in result.get("speakers") or []:
        speakers.append(
            {
                "speaker_id": row.get("speaker_id"),
                "role": row.get("role"),
                "source": "prediction_draft",
            }
        )
    draft["speakers"] = speakers
    timeline = list(result.get("timeline") or [])
    speech = [row for row in timeline if row.get("role") != "silence"]
    grouped, _ = words_by_turn(speech, result.get("words") or [])
    texts = {id(row): text_of(words) for row, words in zip(speech, grouped)}
    turns = []
    for row in timeline:
        if row.get("role") == "silence":
            speaker = "silence"
        elif row.get("speaker_id") == "OVERLAP" or row.get("role") == "unknown":
            speaker = "OVERLAP"
        else:
            speaker = str(row.get("speaker_id") or "UNKNOWN")
        start = float(row.get("start_s") or 0)
        end = float(row.get("end_s") or start)
        text = texts.get(id(row), "")
        turns.append(
            {
                "start_s": start,
                "end_s": end,
                "speaker_id": speaker if SPEAKER_RE.match(speaker) else "UNKNOWN",
                "speaker_label": speaker,
                "overlap": speaker == "OVERLAP",
                "unknown": speaker in {"UNKNOWN", "OVERLAP"},
                "transcript": text,
                "question": False,
                "review_status": "draft",
            }
        )
    draft["turns"] = turns
    draft["questions"] = [
        {
            "start_s": q.get("start_s"),
            "end_s": q.get("end_s"),
            "speaker_id": q.get("asker_speaker_id"),
            "text": q.get("text"),
            "question_status": "predicted",
            "review_status": "draft",
        }
        for q in result.get("questions") or []
    ]
    draft["notes"] = (
        "This draft was copied from automated predictions so a reviewer can correct it. "
        "It is not verified ground truth until review_status is verified."
    )
    return draft
