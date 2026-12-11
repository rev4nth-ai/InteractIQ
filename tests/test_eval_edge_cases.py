"""
Phase 6 evaluation edge cases using synthetic ground truth only.

These fixtures are NOT classroom recordings and must not be treated as real results.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from classroom_analytics.labels_io import GtQuestion, GtTurn, load_recording_labels
from classroom_analytics.pipeline.eval_metrics import (
    compute_der,
    evaluate_result,
    question_prf,
    timeline_to_segments,
)
from classroom_analytics.pipeline.teacher_eval import (
    gt_teacher_talk_s,
    map_pred_to_gt,
)
from classroom_analytics.pipeline.timeline import SpeakerSegment


def _write_labels(
    root: Path,
    rid: str,
    *,
    turns: list[dict],
    questions: list[dict] | None = None,
    start_s: float = 0.0,
    end_s: float = 30.0,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{rid}.meta.json").write_text(
        json.dumps(
            {
                "recording_id": rid,
                "labelled_range": {"start_s": start_s, "end_s": end_s},
                "annotator": "SYN",
                "notes": "SYNTHETIC — not a real classroom recording",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / f"{rid}.turns.jsonl").write_text(
        "\n".join(json.dumps(t) for t in turns) + "\n",
        encoding="utf-8",
    )
    qlines = questions or []
    (root / f"{rid}.questions.jsonl").write_text(
        ("\n".join(json.dumps(q) for q in qlines) + ("\n" if qlines else "")),
        encoding="utf-8",
    )
    return root


def _result(
    rid: str,
    timeline: list[dict],
    *,
    speakers: list[dict] | None = None,
    questions: list[dict] | None = None,
    duration_s: float = 30.0,
    teacher_talk_s: float | None = None,
) -> dict:
    if speakers is None:
        # Infer roles from timeline
        ids = sorted(
            {
                str(r["speaker_id"])
                for r in timeline
                if r.get("speaker_id") is not None
            }
        )
        speakers = []
        for i, spk in enumerate(ids):
            role = "teacher" if i == 0 else "student"
            speakers.append({"speaker_id": spk, "role": role, "total_speech_s": 0.0})
    metrics = {}
    if teacher_talk_s is not None:
        metrics["teacher_talk_s"] = teacher_talk_s
    return {
        "schema_version": "0.1.0-provisional",
        "meta": {
            "recording_id": rid,
            "duration_s": duration_s,
            "realtime_factor": 0.5,
            "methods": {
                "speaker_count": "synthetic",
                "teacher_rule": "synthetic",
            },
            "privacy": {"audio_exported": False, "labels_only": True},
            "synthetic": True,
            "notes": "SYNTHETIC evaluation fixture — not real classroom results",
        },
        "speakers": speakers,
        "metrics": metrics,
        "timeline": timeline,
        "questions": questions or [],
    }


@pytest.fixture
def synth_gt(tmp_path: Path) -> Path:
    """Simple T / S1 / silence / T timeline (synthetic)."""
    return _write_labels(
        tmp_path / "labels",
        "synth_base",
        end_s=20.0,
        turns=[
            {"start_s": 0.0, "end_s": 5.0, "label": "T"},
            {"start_s": 5.0, "end_s": 6.0, "label": "silence"},
            {"start_s": 6.0, "end_s": 9.0, "label": "S1"},
            {"start_s": 9.0, "end_s": 14.0, "label": "T"},
            {"start_s": 14.0, "end_s": 20.0, "label": "silence"},
        ],
        questions=[
            {
                "start_s": 1.0,
                "end_s": 2.5,
                "label": "T",
                "text": "What is 2+2?",
            },
            {
                "start_s": 6.5,
                "end_s": 7.5,
                "label": "S1",
                "text": "Is it 4?",
            },
        ],
    )


def test_perfect_speaker_match_low_der(synth_gt: Path) -> None:
    result = _result(
        "synth_base",
        [
            {"start_s": 0.0, "end_s": 5.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 5.0, "end_s": 6.0, "speaker_id": None, "role": "silence"},
            {"start_s": 6.0, "end_s": 9.0, "speaker_id": "SPK_01", "role": "student"},
            {"start_s": 9.0, "end_s": 14.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 14.0, "end_s": 20.0, "speaker_id": None, "role": "silence"},
        ],
        speakers=[
            {"speaker_id": "SPK_00", "role": "teacher", "total_speech_s": 10.0},
            {"speaker_id": "SPK_01", "role": "student", "total_speech_s": 3.0},
        ],
        questions=[
            {
                "start_s": 1.0,
                "end_s": 2.5,
                "asker_role": "teacher",
                "asker_speaker_id": "SPK_00",
            },
            {
                "start_s": 6.5,
                "end_s": 7.5,
                "asker_role": "student",
                "asker_speaker_id": "SPK_01",
            },
        ],
        duration_s=20.0,
    )
    report = evaluate_result(result, labels_dir=synth_gt, collar_s=0.25)
    assert report.der < 0.05
    assert report.speaker_count_error == 0
    assert report.mapping["SPK_00"] == "T"
    assert report.mapping["SPK_01"] == "S1"
    assert report.questions_teacher.f1 == 1.0
    assert report.questions_student.f1 == 1.0
    # Teacher talk: 5 + 5 = 10s
    assert report.teacher_talk_gt_s == pytest.approx(10.0)
    assert report.teacher_talk_abs_error_s == pytest.approx(0.0)


def test_speaker_id_permutation_invariant(synth_gt: Path) -> None:
    """Swapped SPK ids should still map correctly → low DER."""
    result = _result(
        "synth_base",
        [
            {"start_s": 0.0, "end_s": 5.0, "speaker_id": "SPK_99", "role": "student"},
            {"start_s": 6.0, "end_s": 9.0, "speaker_id": "SPK_01", "role": "teacher"},
            {"start_s": 9.0, "end_s": 14.0, "speaker_id": "SPK_99", "role": "student"},
        ],
        speakers=[
            # Intentionally wrong role labels on speakers list — mapping is from overlap.
            {"speaker_id": "SPK_99", "role": "student", "total_speech_s": 10.0},
            {"speaker_id": "SPK_01", "role": "teacher", "total_speech_s": 3.0},
        ],
        duration_s=20.0,
    )
    report = evaluate_result(result, labels_dir=synth_gt, collar_s=0.25)
    assert report.mapping["SPK_99"] == "T"
    assert report.mapping["SPK_01"] == "S1"
    assert report.der < 0.05


def test_missing_speaker_increases_miss(synth_gt: Path) -> None:
    # Predict only teacher; S1 speech becomes miss
    result = _result(
        "synth_base",
        [
            {"start_s": 0.0, "end_s": 5.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 9.0, "end_s": 14.0, "speaker_id": "SPK_00", "role": "teacher"},
        ],
        speakers=[{"speaker_id": "SPK_00", "role": "teacher", "total_speech_s": 10.0}],
        duration_s=20.0,
    )
    report = evaluate_result(result, labels_dir=synth_gt, collar_s=0.25)
    assert report.speaker_count_pred == 1
    assert report.speaker_count_gt == 2
    assert report.speaker_count_error == -1
    assert report.der_components["miss"] > 0.15
    assert report.der > 0.15


def test_extra_predicted_speaker_false_alarm(synth_gt: Path) -> None:
    result = _result(
        "synth_base",
        [
            {"start_s": 0.0, "end_s": 5.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 6.0, "end_s": 9.0, "speaker_id": "SPK_01", "role": "student"},
            {"start_s": 9.0, "end_s": 14.0, "speaker_id": "SPK_00", "role": "teacher"},
            # Extra speech during GT silence
            {"start_s": 15.0, "end_s": 18.0, "speaker_id": "SPK_02", "role": "student"},
        ],
        speakers=[
            {"speaker_id": "SPK_00", "role": "teacher", "total_speech_s": 10.0},
            {"speaker_id": "SPK_01", "role": "student", "total_speech_s": 3.0},
            {"speaker_id": "SPK_02", "role": "student", "total_speech_s": 3.0},
        ],
        duration_s=20.0,
    )
    report = evaluate_result(result, labels_dir=synth_gt, collar_s=0.25)
    assert report.speaker_count_error == 1
    assert report.der_components["false_alarm"] > 0.0
    assert report.der > 0.0


def test_partial_overlap_speaker_error(synth_gt: Path) -> None:
    # S1 window attributed to teacher id → speaker error / miss patterns
    result = _result(
        "synth_base",
        [
            {"start_s": 0.0, "end_s": 5.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 6.0, "end_s": 9.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 9.0, "end_s": 14.0, "speaker_id": "SPK_00", "role": "teacher"},
        ],
        speakers=[{"speaker_id": "SPK_00", "role": "teacher", "total_speech_s": 13.0}],
        duration_s=20.0,
    )
    report = evaluate_result(result, labels_dir=synth_gt, collar_s=0.25)
    assert report.der > 0.1
    # Either miss (if mapping drops S1) or speaker_error when frames mapped wrongly
    assert (
        report.der_components["miss"] + report.der_components["speaker_error"] > 0.1
    )


def test_incorrect_teacher_identity_talk_time(synth_gt: Path) -> None:
    """If the wrong SPK is marked teacher, talk-time error rises vs GT T."""
    result = _result(
        "synth_base",
        [
            {"start_s": 0.0, "end_s": 5.0, "speaker_id": "SPK_00", "role": "student"},
            {"start_s": 6.0, "end_s": 9.0, "speaker_id": "SPK_01", "role": "teacher"},
            {"start_s": 9.0, "end_s": 14.0, "speaker_id": "SPK_00", "role": "student"},
        ],
        speakers=[
            {"speaker_id": "SPK_00", "role": "student", "total_speech_s": 10.0},
            {"speaker_id": "SPK_01", "role": "teacher", "total_speech_s": 3.0},
        ],
        duration_s=20.0,
    )
    report = evaluate_result(result, labels_dir=synth_gt, collar_s=0.25)
    assert report.teacher_talk_gt_s == pytest.approx(10.0)
    # Predicted teacher talk uses speakers[].role == teacher → SPK_01 = 3s
    assert report.teacher_talk_pred_s == pytest.approx(3.0)
    assert report.teacher_talk_abs_error_s == pytest.approx(7.0)


def test_incorrect_question_labels(synth_gt: Path) -> None:
    result = _result(
        "synth_base",
        [
            {"start_s": 0.0, "end_s": 5.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 6.0, "end_s": 9.0, "speaker_id": "SPK_01", "role": "student"},
            {"start_s": 9.0, "end_s": 14.0, "speaker_id": "SPK_00", "role": "teacher"},
        ],
        speakers=[
            {"speaker_id": "SPK_00", "role": "teacher", "total_speech_s": 10.0},
            {"speaker_id": "SPK_01", "role": "student", "total_speech_s": 3.0},
        ],
        # Wrong time + swapped roles
        questions=[
            {
                "start_s": 16.0,
                "end_s": 17.0,
                "asker_role": "student",
            },
            {
                "start_s": 1.0,
                "end_s": 2.5,
                "asker_role": "student",  # was teacher in GT
            },
        ],
        duration_s=20.0,
    )
    report = evaluate_result(result, labels_dir=synth_gt, collar_s=0.25)
    assert report.questions_teacher.fn >= 1
    assert report.questions_teacher.f1 < 1.0
    assert report.questions_student.fp >= 1


def test_teacher_talk_time_from_timeline_gt() -> None:
    turns = [
        GtTurn(0.0, 4.0, "T"),
        GtTurn(4.0, 5.0, "silence"),
        GtTurn(5.0, 7.0, "S1"),
        GtTurn(7.0, 10.0, "T"),
    ]
    assert gt_teacher_talk_s(turns, start_s=0.0, end_s=10.0) == pytest.approx(7.0)
    assert gt_teacher_talk_s(turns, start_s=3.0, end_s=8.0) == pytest.approx(2.0)


def test_question_prf_formulas() -> None:
    pred = [
        {"start_s": 0.0, "end_s": 1.0, "asker_role": "teacher"},
        {"start_s": 5.0, "end_s": 6.0, "asker_role": "teacher"},
    ]
    gt = [
        GtQuestion(0.0, 1.0, "T", "a?"),
        GtQuestion(10.0, 11.0, "T", "b?"),
    ]
    prf = question_prf(pred, gt, role="teacher", start_s=0.0, end_s=60.0)
    # 1 TP, 1 FP, 1 FN → P=0.5 R=0.5 F1=0.5
    assert prf.tp == 1 and prf.fp == 1 and prf.fn == 1
    assert prf.precision == pytest.approx(0.5)
    assert prf.recall == pytest.approx(0.5)
    assert prf.f1 == pytest.approx(0.5)


def test_der_is_frame_based_with_collar(synth_gt: Path) -> None:
    _, turns, _ = load_recording_labels(synth_gt, "synth_base")
    segs = [
        SpeakerSegment("SPK_00", 0.0, 5.0),
        SpeakerSegment("SPK_01", 6.0, 9.0),
        SpeakerSegment("SPK_00", 9.0, 14.0),
    ]
    der, comp = compute_der(segs, turns, start_s=0.0, end_s=20.0, collar_s=0.25)
    assert "collar_s" in comp
    assert comp["collar_s"] == 0.25
    assert der == pytest.approx(
        comp["false_alarm"] + comp["miss"] + comp["speaker_error"]
    )
