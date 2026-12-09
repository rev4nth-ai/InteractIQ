"""P6 evaluation metrics tests."""

import json
from pathlib import Path

from classroom_analytics.pipeline.eval_metrics import (
    evaluate_result,
    question_prf,
    write_results_tables,
)
from classroom_analytics.labels_io import GtQuestion


def test_evaluate_example_class_fixture() -> None:
    result = json.loads(
        Path("schemas/example_class_result.json").read_text(encoding="utf-8")
    )
    report = evaluate_result(result, labels_dir=Path("labels"), collar_s=0.25)
    assert report.recording_id == "example_class"
    assert report.der >= 0.0
    # Nearly matching timeline → low DER
    assert report.der < 0.2
    assert report.speaker_count_gt == 3  # T, S1, S2
    assert report.questions_teacher.f1 == 1.0
    assert report.questions_student.f1 == 1.0
    assert report.realtime_factor == 0.85


def test_question_prf_mismatch() -> None:
    pred = [
        {
            "start_s": 0.0,
            "end_s": 1.0,
            "asker_role": "teacher",
        }
    ]
    gt = [GtQuestion(10.0, 11.0, "T", "hello?")]
    prf = question_prf(pred, gt, role="teacher", start_s=0.0, end_s=60.0)
    assert prf.tp == 0
    assert prf.fp == 1
    assert prf.fn == 1
    assert prf.f1 == 0.0


def test_write_tables(tmp_path: Path) -> None:
    result = json.loads(
        Path("schemas/example_class_result.json").read_text(encoding="utf-8")
    )
    report = evaluate_result(result, labels_dir=Path("labels"))
    jpath, mpath = write_results_tables(report, tmp_path)
    assert jpath.is_file()
    assert "DER" in mpath.read_text(encoding="utf-8")
