"""Teacher identification + eval unit tests."""

from pathlib import Path

from classroom_analytics.labels_io import GtTurn, load_recording_labels
from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.teacher import identify_teacher, score_t1
from classroom_analytics.pipeline.teacher_eval import (
    ablation_a2_table,
    evaluate_teacher_rule,
    map_pred_to_gt,
)
from classroom_analytics.pipeline.timeline import SpeakerSegment


def _segments_teacher_heavy() -> list[SpeakerSegment]:
    # SPK_00 talks most + opens the lesson
    return [
        SpeakerSegment("SPK_00", 0.0, 80.0),
        SpeakerSegment("SPK_01", 80.0, 90.0),
        SpeakerSegment("SPK_00", 90.0, 150.0),
        SpeakerSegment("SPK_02", 150.0, 160.0),
        SpeakerSegment("SPK_00", 160.0, 200.0),
    ]


def test_t1_picks_longest_early_speaker() -> None:
    segs = _segments_teacher_heavy()
    scores = score_t1(segs, early_s=120.0)
    assert max(scores, key=scores.get) == "SPK_00"  # type: ignore[arg-type]
    d = identify_teacher(segs, rule="T1")
    assert d.teacher_speaker_id == "SPK_00"
    assert d.role_map["SPK_00"] == "teacher"
    assert d.role_map["SPK_01"] == "student"


def test_t2_uses_questions_and_lexicon() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 20.0),  # less talk
        SpeakerSegment("SPK_01", 20.0, 100.0),  # more talk but student-like
    ]
    words = [
        Word("What", 1.0, 1.2, "en"),
        Word("is", 1.2, 1.3, "en"),
        Word("photosynthesis?", 1.3, 2.0, "en"),
        Word("Everyone", 3.0, 3.4, "en"),
        Word("please", 3.4, 3.6, "en"),
        Word("open", 3.6, 3.8, "en"),
        Word("your", 3.8, 4.0, "en"),
        Word("books", 4.0, 4.3, "en"),
        Word("yeah", 25.0, 25.3, "en"),
        Word("ok", 50.0, 50.2, "en"),
    ]
    # Attach teacher lexicon/questions to SPK_00 via timestamps in 0-20
    d = identify_teacher(segs, words, rule="T2")
    assert d.teacher_speaker_id == "SPK_00"


def test_the_default_rule_combines_the_clues() -> None:
    segs = _segments_teacher_heavy()
    d = identify_teacher(segs, words=None, rule="T1+T2")
    assert d.teacher_speaker_id == "SPK_00"
    assert d.rule == "talk+exchanges+questions"


def test_hungarian_maps_teacher() -> None:
    segs = _segments_teacher_heavy()
    gt = [
        GtTurn(0.0, 80.0, "T"),
        GtTurn(80.0, 90.0, "S1"),
        GtTurn(90.0, 150.0, "T"),
        GtTurn(150.0, 160.0, "S2"),
        GtTurn(160.0, 200.0, "T"),
    ]
    mapping = map_pred_to_gt(segs, gt, start_s=0.0, end_s=200.0)
    assert mapping.get("SPK_00") == "T"
    ev = evaluate_teacher_rule(segs, gt, start_s=0.0, end_s=200.0, rule="T1")
    assert ev.teacher_correct is True
    assert ev.teacher_talk_abs_error_s < 1.0


def test_ablation_a2_three_rows() -> None:
    segs = _segments_teacher_heavy()
    gt = [GtTurn(0.0, 200.0, "T")]
    rows = ablation_a2_table(segs, gt, start_s=0.0, end_s=200.0)
    assert len(rows) == 3
    assert {r.rule for r in rows} >= {"T1", "T2", "T1+T2"} or all(
        r.rule in {"T1", "T2", "T1+T2"} for r in rows
    )


def test_load_example_labels() -> None:
    meta, turns, questions = load_recording_labels(Path("labels"), "example_class")
    assert meta.recording_id == "example_class"
    assert turns
    assert questions
