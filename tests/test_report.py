"""P5 report rendering tests (no audio)."""

from classroom_analytics.pipeline.report import render_html, render_markdown, write_reports


def _sample_result() -> dict:
    return {
        "schema_version": "0.1.0-provisional",
        "meta": {
            "recording_id": "demo",
            "audio_path_basename": "demo.wav",
            "duration_s": 100.0,
            "device": "cpu",
            "tool_version": "0.1.0",
            "methods": {"teacher_rule": "T1+T2"},
        },
        "metrics": {
            "teacher_talk_pct": 50.0,
            "student_talk_pct": 20.0,
            "silence_pct": 30.0,
            "teacher_talk_s": 50.0,
            "student_talk_s": 20.0,
            "silence_s": 30.0,
            "num_distinct_students": 2,
            "questions_teacher": 1,
            "questions_student": 1,
            "longest_uninterrupted_teacher_s": 40.0,
            "wait_time_avg_s": 2.5,
            "teacher_questions_unanswered": 0,
        },
        "timeline": [
            {"start_s": 0.0, "end_s": 50.0, "speaker_id": "SPK_00", "role": "teacher"},
            {"start_s": 50.0, "end_s": 70.0, "speaker_id": "SPK_01", "role": "student"},
            {"start_s": 70.0, "end_s": 100.0, "speaker_id": None, "role": "silence"},
        ],
        "questions": [
            {
                "id": "Q1",
                "text": "What is gravity?",
                "start_s": 10.0,
                "end_s": 12.0,
                "asker_role": "teacher",
                "asker_speaker_id": "SPK_00",
                "method": "text",
            },
            {
                "id": "Q2",
                "text": "Is it a force?",
                "start_s": 55.0,
                "end_s": 56.0,
                "asker_role": "student",
                "asker_speaker_id": "SPK_01",
                "method": "text",
            },
        ],
        "report_examples": {"example_questions": ["Q1", "Q2"]},
    }


def test_markdown_has_sections() -> None:
    md = render_markdown(_sample_result())
    assert "Talk-time timeline" in md
    assert "Key metrics" in md
    assert "Example questions" in md
    assert "What is gravity?" in md
    assert "demo.wav" in md
    assert "audio not embedded" in md.lower() or "not embedded" in md.lower()


def test_html_has_timeline_and_no_audio_tag() -> None:
    doc = render_html(_sample_result())
    assert "<audio" not in doc.lower()
    assert "Talk-time timeline" in doc
    assert "What is gravity?" in doc
    assert "class=\"timeline\"" in doc


def test_write_reports(tmp_path) -> None:
    art = write_reports(_sample_result(), tmp_path)
    assert art.md_path.is_file()
    assert art.html_path.is_file()
    assert "Teacher talk" in art.md_path.read_text(encoding="utf-8")
