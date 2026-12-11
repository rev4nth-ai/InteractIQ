"""Ground-truth label schema validation tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from classroom_analytics.labels_io import (
    GtMeta,
    GtQuestion,
    GtTurn,
    LabelValidationError,
    load_recording_labels,
    validate_question,
    validate_recording_labels,
    validate_turn,
    validate_turns,
)


def test_example_class_labels_validate() -> None:
    meta, turns, questions = load_recording_labels(Path("labels"), "example_class")
    assert meta.recording_id == "example_class"
    assert meta.end_s - meta.start_s >= 600.0
    assert turns
    assert questions


def test_reject_end_before_start() -> None:
    with pytest.raises(LabelValidationError):
        validate_turn(GtTurn(1.0, 0.5, "T"))


def test_reject_bad_speaker_label() -> None:
    with pytest.raises(LabelValidationError):
        validate_turn(GtTurn(0.0, 1.0, "Teacher"))
    with pytest.raises(LabelValidationError):
        validate_question(GtQuestion(0.0, 1.0, "silence", "?"))


def test_reject_speech_overlap() -> None:
    turns = [
        GtTurn(0.0, 2.0, "T"),
        GtTurn(1.0, 3.0, "S1"),
    ]
    with pytest.raises(LabelValidationError, match="overlapping speech"):
        validate_turns(turns)


def test_allow_silence_adjacent_to_speech() -> None:
    turns = [
        GtTurn(0.0, 2.0, "T"),
        GtTurn(2.0, 3.0, "silence"),
        GtTurn(3.0, 4.0, "S1"),
    ]
    validate_turns(turns)  # no raise


def test_reject_outside_labelled_range() -> None:
    meta = GtMeta("x", 0.0, 10.0)
    turns = [GtTurn(0.0, 12.0, "T")]
    with pytest.raises(LabelValidationError, match="labelled_range"):
        validate_recording_labels(meta, turns, [])


def test_reject_meta_id_mismatch(tmp_path: Path) -> None:
    (tmp_path / "class_a.meta.json").write_text(
        json.dumps(
            {
                "recording_id": "class_b",
                "labelled_range": {"start_s": 0.0, "end_s": 60.0},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "class_a.turns.jsonl").write_text(
        '{"start_s": 0.0, "end_s": 1.0, "label": "T"}\n',
        encoding="utf-8",
    )
    with pytest.raises(LabelValidationError, match="recording_id"):
        load_recording_labels(tmp_path, "class_a")
