"""P4 word assign, questions, wait time, metrics."""

from classroom_analytics.pipeline.asr import Word
from classroom_analytics.pipeline.metrics import compute_metrics, compute_wait_times
from classroom_analytics.pipeline.p4 import run_p4
from classroom_analytics.pipeline.questions import detect_questions
from classroom_analytics.pipeline.teacher import TeacherDecision
from classroom_analytics.pipeline.timeline import SpeakerSegment
from classroom_analytics.pipeline.vad import VadSegment
from classroom_analytics.pipeline.word_assign import assign_words


def test_boundary_majority_overlap() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 1.0),
        SpeakerSegment("SPK_01", 1.0, 2.0),
    ]
    role_map = {"SPK_00": "teacher", "SPK_01": "student"}
    # Word mostly on SPK_01 but starts in SPK_00
    words = [Word("hello", 0.8, 1.5, "en")]
    assigned = assign_words(words, segs, role_map, teacher_id="SPK_00")
    assert len(assigned) == 1
    assert assigned[0].boundary is True
    assert assigned[0].speaker_id == "SPK_01"  # 0.5s vs 0.2s
    assert "SPK_00" in (assigned[0].overlap_speakers or [])


def test_silence_gap_unknown() -> None:
    segs = [SpeakerSegment("SPK_00", 0.0, 1.0)]
    role_map = {"SPK_00": "teacher"}
    words = [Word("echo", 5.0, 5.2, "en")]
    assigned = assign_words(words, segs, role_map, silence_eps_s=0.25)
    assert assigned[0].speaker_id == "UNKNOWN"


def test_question_and_wait_time() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 5.0),
        SpeakerSegment("SPK_01", 7.0, 9.0),
    ]
    role_map = {"SPK_00": "teacher", "SPK_01": "student"}
    words = [
        Word("What", 1.0, 1.2, "en"),
        Word("is", 1.2, 1.4, "en"),
        Word("gravity?", 1.4, 2.0, "en"),
    ]
    assigned = assign_words(words, segs, role_map, teacher_id="SPK_00")
    qs = detect_questions(assigned)
    assert qs
    assert qs[0].asker_role == "teacher"
    avg, unanswered, waits = compute_wait_times(qs, segs, role_map)
    assert unanswered == 0
    assert avg is not None
    assert abs(avg - (7.0 - 2.0)) < 1e-6


def test_unanswered_teacher_question() -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 5.0),
        SpeakerSegment("SPK_00", 6.0, 8.0),
    ]
    role_map = {"SPK_00": "teacher"}
    words = [Word("Ready?", 1.0, 1.5, "en")]
    assigned = assign_words(words, segs, role_map, teacher_id="SPK_00")
    qs = detect_questions(assigned)
    avg, unanswered, _ = compute_wait_times(qs, segs, role_map)
    assert unanswered >= 1
    assert avg is None


def test_run_p4_writes_result(tmp_path) -> None:
    segs = [
        SpeakerSegment("SPK_00", 0.0, 10.0),
        SpeakerSegment("SPK_01", 12.0, 15.0),
    ]
    decision = TeacherDecision(
        teacher_speaker_id="SPK_00",
        role_map={"SPK_00": "teacher", "SPK_01": "student"},
        rule="T1",
        scores_t1={"SPK_00": 1.0, "SPK_01": 0.2},
        scores_t2={},
    )
    words = [
        Word("What", 1.0, 1.2, "en"),
        Word("happened?", 1.2, 1.8, "en"),
        Word("Yes", 12.5, 12.8, "en"),
    ]
    vad = [VadSegment(0.0, 10.0), VadSegment(12.0, 15.0)]
    art = run_p4(
        recording_id="unit_test",
        out_dir=tmp_path,
        audio_basename="unit_test.wav",
        duration_s=20.0,
        segments=segs,
        role_decision=decision,
        words=words,
        vad_segments=vad,
        realtime_factor=0.5,
    )
    assert art.result_path.is_file()
    doc = art.result
    assert doc["schema_version"] == "0.1.0-provisional"
    for key in (
        "teacher_talk_pct",
        "student_talk_pct",
        "silence_pct",
        "num_distinct_students",
        "questions_teacher",
        "questions_student",
        "longest_uninterrupted_teacher_s",
        "wait_time_avg_s",
    ):
        assert key in doc["metrics"]
    assert doc["words"]
    assert doc["questions"]
    m = compute_metrics(segs, decision.role_map, art.questions, duration_s=20.0, vad_segments=vad)
    assert m.teacher_talk_s > 0
