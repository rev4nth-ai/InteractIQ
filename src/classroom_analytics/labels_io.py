"""Load and validate ground-truth turn / question labels (no audio)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

# Anonymous classroom labels only — never real student names.
_SPEECH_LABEL_RE = re.compile(r"^(T|S\d+)$")
_ANY_TURN_LABEL_RE = re.compile(r"^(T|S\d+|silence)$", re.IGNORECASE)


@dataclass(frozen=True)
class GtTurn:
    start_s: float
    end_s: float
    label: str  # T, S1, S2, silence, …


@dataclass(frozen=True)
class GtQuestion:
    start_s: float
    end_s: float
    label: str
    text: str = ""


@dataclass(frozen=True)
class GtMeta:
    recording_id: str
    start_s: float
    end_s: float
    annotator: str = ""
    notes: str = ""


class LabelValidationError(ValueError):
    """Raised when ground-truth files violate the annotation schema."""


def _require_finite(name: str, value: float) -> float:
    if value != value:  # NaN
        raise LabelValidationError(f"{name} must be a finite number, got NaN")
    if value in (float("inf"), float("-inf")):
        raise LabelValidationError(f"{name} must be finite, got {value}")
    return value


def validate_turn(turn: GtTurn, *, index: int | None = None) -> None:
    prefix = f"turns[{index}]" if index is not None else "turn"
    _require_finite(f"{prefix}.start_s", turn.start_s)
    _require_finite(f"{prefix}.end_s", turn.end_s)
    if turn.start_s < 0:
        raise LabelValidationError(f"{prefix}.start_s must be >= 0, got {turn.start_s}")
    if turn.end_s <= turn.start_s:
        raise LabelValidationError(
            f"{prefix} requires end_s > start_s, got [{turn.start_s}, {turn.end_s}]"
        )
    if not _ANY_TURN_LABEL_RE.match(turn.label):
        raise LabelValidationError(
            f"{prefix}.label must be T, S1/S2/…, or silence; got {turn.label!r}"
        )


def validate_question(q: GtQuestion, *, index: int | None = None) -> None:
    prefix = f"questions[{index}]" if index is not None else "question"
    _require_finite(f"{prefix}.start_s", q.start_s)
    _require_finite(f"{prefix}.end_s", q.end_s)
    if q.start_s < 0:
        raise LabelValidationError(f"{prefix}.start_s must be >= 0, got {q.start_s}")
    if q.end_s <= q.start_s:
        raise LabelValidationError(
            f"{prefix} requires end_s > start_s, got [{q.start_s}, {q.end_s}]"
        )
    if not _SPEECH_LABEL_RE.match(q.label):
        raise LabelValidationError(
            f"{prefix}.label must be T or S# (asker role); got {q.label!r}"
        )


def validate_meta(meta: GtMeta) -> None:
    _require_finite("labelled_range.start_s", meta.start_s)
    _require_finite("labelled_range.end_s", meta.end_s)
    if meta.start_s < 0:
        raise LabelValidationError("labelled_range.start_s must be >= 0")
    if meta.end_s <= meta.start_s:
        raise LabelValidationError(
            "labelled_range requires end_s > start_s "
            f"(got [{meta.start_s}, {meta.end_s}])"
        )
    if not meta.recording_id.strip():
        raise LabelValidationError("recording_id must be non-empty")


def _speech_overlap_seconds(a: GtTurn, b: GtTurn) -> float:
    """Overlap duration for two non-silence turns."""
    if a.label.lower() == "silence" or b.label.lower() == "silence":
        return 0.0
    return max(0.0, min(a.end_s, b.end_s) - max(a.start_s, b.start_s))


def validate_turns(
    turns: list[GtTurn],
    *,
    labelled_start_s: float | None = None,
    labelled_end_s: float | None = None,
    allow_speech_overlap: bool = False,
    max_speech_overlap_s: float = 0.05,
) -> None:
    """
    Validate turn rows.

    Speech-vs-speech overlaps larger than ``max_speech_overlap_s`` are rejected
    unless ``allow_speech_overlap`` is True. Silence may abut or fill gaps.
    """
    for i, t in enumerate(turns):
        validate_turn(t, index=i)
        if labelled_start_s is not None and t.start_s < labelled_start_s - 1e-6:
            raise LabelValidationError(
                f"turns[{i}] starts before labelled_range "
                f"({t.start_s} < {labelled_start_s})"
            )
        if labelled_end_s is not None and t.end_s > labelled_end_s + 1e-6:
            raise LabelValidationError(
                f"turns[{i}] ends after labelled_range "
                f"({t.end_s} > {labelled_end_s})"
            )

    if allow_speech_overlap:
        return

    for i in range(len(turns)):
        for j in range(i + 1, len(turns)):
            ov = _speech_overlap_seconds(turns[i], turns[j])
            if ov > max_speech_overlap_s:
                raise LabelValidationError(
                    f"overlapping speech turns[{i}] ({turns[i].label} "
                    f"[{turns[i].start_s},{turns[i].end_s}]) and turns[{j}] "
                    f"({turns[j].label} [{turns[j].start_s},{turns[j].end_s}]) "
                    f"overlap {ov:.3f}s > {max_speech_overlap_s}s"
                )


def validate_questions(
    questions: list[GtQuestion],
    *,
    labelled_start_s: float | None = None,
    labelled_end_s: float | None = None,
) -> None:
    for i, q in enumerate(questions):
        validate_question(q, index=i)
        if labelled_start_s is not None and q.start_s < labelled_start_s - 1e-6:
            raise LabelValidationError(
                f"questions[{i}] starts before labelled_range"
            )
        if labelled_end_s is not None and q.end_s > labelled_end_s + 1e-6:
            raise LabelValidationError(
                f"questions[{i}] ends after labelled_range"
            )


def validate_recording_labels(
    meta: GtMeta,
    turns: list[GtTurn],
    questions: list[GtQuestion],
    *,
    allow_speech_overlap: bool = False,
) -> None:
    validate_meta(meta)
    validate_turns(
        turns,
        labelled_start_s=meta.start_s,
        labelled_end_s=meta.end_s,
        allow_speech_overlap=allow_speech_overlap,
    )
    validate_questions(
        questions,
        labelled_start_s=meta.start_s,
        labelled_end_s=meta.end_s,
    )


def load_meta(path: Path) -> GtMeta:
    doc = json.loads(path.read_text(encoding="utf-8"))
    rng = doc.get("labelled_range") or {}
    meta = GtMeta(
        recording_id=str(doc.get("recording_id") or path.stem.replace(".meta", "")),
        start_s=float(rng.get("start_s", 0.0)),
        end_s=float(rng.get("end_s", 0.0)),
        annotator=str(doc.get("annotator") or ""),
        notes=str(doc.get("notes") or ""),
    )
    validate_meta(meta)
    return meta


def load_turns_jsonl(path: Path, *, validate: bool = True) -> list[GtTurn]:
    turns: list[GtTurn] = []
    for line_no, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LabelValidationError(
                f"{path.name} line {line_no}: invalid JSON ({exc})"
            ) from exc
        for key in ("start_s", "end_s", "label"):
            if key not in row:
                raise LabelValidationError(
                    f"{path.name} line {line_no}: missing required field {key!r}"
                )
        turns.append(
            GtTurn(
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                label=str(row["label"]),
            )
        )
    if validate:
        validate_turns(turns)
    return turns


def load_questions_jsonl(path: Path, *, validate: bool = True) -> list[GtQuestion]:
    out: list[GtQuestion] = []
    for line_no, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LabelValidationError(
                f"{path.name} line {line_no}: invalid JSON ({exc})"
            ) from exc
        for key in ("start_s", "end_s", "label"):
            if key not in row:
                raise LabelValidationError(
                    f"{path.name} line {line_no}: missing required field {key!r}"
                )
        out.append(
            GtQuestion(
                start_s=float(row["start_s"]),
                end_s=float(row["end_s"]),
                label=str(row["label"]),
                text=str(row.get("text") or ""),
            )
        )
    if validate:
        validate_questions(out)
    return out


def load_recording_labels(
    labels_dir: Path,
    recording_id: str,
    *,
    validate: bool = True,
    allow_speech_overlap: bool = False,
) -> tuple[GtMeta, list[GtTurn], list[GtQuestion]]:
    labels_dir = Path(labels_dir)
    meta_path = labels_dir / f"{recording_id}.meta.json"
    turns_path = labels_dir / f"{recording_id}.turns.jsonl"
    if not meta_path.is_file():
        raise FileNotFoundError(f"missing labels meta: {meta_path}")
    if not turns_path.is_file():
        raise FileNotFoundError(f"missing labels turns: {turns_path}")

    meta = load_meta(meta_path)
    if meta.recording_id != recording_id:
        # Allow stem mismatch only if empty was defaulted; otherwise warn via error
        # when IDs clearly disagree.
        if meta.recording_id and meta.recording_id != recording_id:
            raise LabelValidationError(
                f"meta.recording_id={meta.recording_id!r} does not match "
                f"requested {recording_id!r}"
            )

    turns = load_turns_jsonl(turns_path, validate=False)
    qpath = labels_dir / f"{recording_id}.questions.jsonl"
    questions = load_questions_jsonl(qpath, validate=False) if qpath.is_file() else []

    if validate:
        validate_recording_labels(
            meta,
            turns,
            questions,
            allow_speech_overlap=allow_speech_overlap,
        )
    return meta, turns, questions
