"""Phase 12 mentor speaker IDs + JSON aliases."""

from __future__ import annotations

from classroom_analytics.pipeline.speaker_ids import mentor_id_map, remap_role_map
from classroom_analytics.pipeline.timeline import SpeakerSegment


def test_mentor_id_map_teacher_and_students():
    role_map = {"SPK_00": "student", "SPK_01": "teacher", "SPK_02": "student"}
    segments = [
        SpeakerSegment("SPK_01", 0.0, 10.0),
        SpeakerSegment("SPK_00", 10.0, 12.0),
        SpeakerSegment("SPK_02", 12.0, 15.0),
    ]
    m = mentor_id_map(role_map, segments, teacher_speaker_id="SPK_01")
    assert m["SPK_01"] == "T"
    assert m["SPK_02"] == "S1"  # more talk than SPK_00
    assert m["SPK_00"] == "S2"
    remapped = remap_role_map(role_map, m)
    assert remapped["T"] == "teacher"
    assert remapped["S1"] == "student"


def test_p4_emits_mentor_fields(tmp_path):
    from classroom_analytics.pipeline.p4 import run_p4
    from classroom_analytics.pipeline.teacher import TeacherDecision

    segments = [
        SpeakerSegment("SPK_00", 0.0, 5.0),
        SpeakerSegment("SPK_01", 5.0, 6.0),
    ]
    decision = TeacherDecision(
        teacher_speaker_id="SPK_00",
        role_map={"SPK_00": "teacher", "SPK_01": "student"},
        rule="T1",
    )
    art = run_p4(
        recording_id="t",
        out_dir=tmp_path,
        audio_basename="t.wav",
        duration_s=10.0,
        segments=segments,
        role_decision=decision,
        words=[],
        pipeline_realtime_factor=1.5,
        mentor_speaker_ids=True,
    )
    r = art.result
    assert r["run"]["rtf"] == 1.5
    assert "cpu" in r["run"] and "ram_gb" in r["run"]
    ids = {s["speaker_id"] for s in r["speakers"]}
    assert "T" in ids
    assert any(i.startswith("S") for i in ids)
    m = r["metrics"]
    assert "teacher_questions" in m
    assert "student_questions" in m
    assert "num_students" in m
    assert "longest_teacher_stretch_s" in m
    assert "avg_wait_time_s" in m
