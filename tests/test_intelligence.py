"""Lesson, speaker, video, classroom, consent, and persistence tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from classroom_analytics.api.app import app
from classroom_analytics.api.db import database_status, list_session_rows, persist_analysis
from classroom_analytics.pipeline.lesson_analytics import analyze_lesson
from classroom_analytics.pipeline.speaker_intelligence import apply_corrections, build_speaker_intelligence
from classroom_analytics.pipeline.video_intel import analyze_video


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.delenv("INTERACTIQ_DATABASE_URL", raising=False)
    return TestClient(app)


def _result() -> dict:
    return {
        "meta": {"duration_s": 12.0},
        "speakers": [
            {"speaker_id": "T1", "role": "teacher", "total_speech_s": 6.0},
            {"speaker_id": "S2", "role": "student", "total_speech_s": 2.0},
            {"speaker_id": "S3", "role": "student", "total_speech_s": 1.0},
        ],
        "timeline": [
            {"start_s": 0.0, "end_s": 6.0, "speaker_id": "T1", "role": "teacher"},
            {"start_s": 6.0, "end_s": 8.0, "speaker_id": "S2", "role": "student"},
            {"start_s": 8.5, "end_s": 9.5, "speaker_id": "S3", "role": "student"},
            {"start_s": 9.5, "end_s": 12.0, "speaker_id": None, "role": "silence"},
        ],
        "words": [
            {"text": "Today", "start_s": 0.2, "end_s": 0.6, "speaker_id": "T1", "role": "teacher"},
            {"text": "we", "start_s": 0.6, "end_s": 0.8, "speaker_id": "T1", "role": "teacher"},
            {"text": "study", "start_s": 0.8, "end_s": 1.2, "speaker_id": "T1", "role": "teacher"},
            {"text": "whales", "start_s": 1.2, "end_s": 1.8, "speaker_id": "T1", "role": "teacher"},
            {"text": "and", "start_s": 1.8, "end_s": 2.0, "speaker_id": "T1", "role": "teacher"},
            {"text": "mammals", "start_s": 2.0, "end_s": 2.6, "speaker_id": "T1", "role": "teacher"},
            {"text": "for", "start_s": 2.6, "end_s": 2.8, "speaker_id": "T1", "role": "teacher"},
            {"text": "example", "start_s": 2.8, "end_s": 3.3, "speaker_id": "T1", "role": "teacher"},
            {"text": "a", "start_s": 3.3, "end_s": 3.4, "speaker_id": "T1", "role": "teacher"},
            {"text": "blue", "start_s": 3.4, "end_s": 3.8, "speaker_id": "T1", "role": "teacher"},
            {"text": "whale", "start_s": 3.8, "end_s": 4.4, "speaker_id": "T1", "role": "teacher"},
            {"text": "What", "start_s": 6.2, "end_s": 6.5, "speaker_id": "S2", "role": "student"},
            {"text": "is", "start_s": 6.5, "end_s": 6.7, "speaker_id": "S2", "role": "student"},
            {"text": "a", "start_s": 6.7, "end_s": 6.8, "speaker_id": "S2", "role": "student"},
            {"text": "mammal", "start_s": 6.8, "end_s": 7.4, "speaker_id": "S2", "role": "student", "overlap_speakers": ["S3"]},
            {"text": "lunch", "start_s": 8.6, "end_s": 9.0, "speaker_id": "S3", "role": "student"},
            {"text": "later", "start_s": 9.0, "end_s": 9.4, "speaker_id": "S3", "role": "student"},
        ],
        "questions": [
            {
                "id": "q1",
                "text": "What is a mammal?",
                "start_s": 6.2,
                "end_s": 7.4,
                "asker_speaker_id": "S2",
                "asker_role": "student",
            }
        ],
        "metrics": {
            "teacher_talk_s": 6.0,
            "student_talk_s": 3.0,
            "silence_s": 3.0,
            "teacher_talk_pct": 50.0,
            "student_talk_pct": 25.0,
            "questions_teacher": 0,
            "questions_student": 1,
        },
    }


def test_lesson_alignment_uses_teacher_context() -> None:
    lesson = analyze_lesson(
        _result(),
        {
            "subject": "Science",
            "topic": "Mammals",
            "key_concepts": ["whale", "mammal"],
            "learning_objectives": ["Identify mammals"],
        },
    )
    assert lesson["has_lesson_context"] is True
    assert lesson["lesson_relevance_pct"] is not None
    assert lesson["practical_example_count"] >= 1
    assert any(item["label"] == "on_topic" for item in lesson["segments"])
    assert "not proof of learning" in lesson["disclaimer"]
    assert lesson["relevant_student_questions"]


def test_lesson_without_context_stays_unclear() -> None:
    lesson = analyze_lesson(_result(), {})
    assert lesson["has_lesson_context"] is False
    assert all(item["label"] == "unclear" for item in lesson["segments"])


def test_speaker_intelligence_is_anonymous_and_not_fixed() -> None:
    intel = build_speaker_intelligence(_result())
    assert intel["forced_speaker_count"] is False
    assert intel["verified_identities"] is False
    assert intel["speaker_count_predicted"] == 3
    labels = {row["anonymous_label"] for row in intel["profiles"]}
    assert "Teacher" in labels
    assert {"Student S2", "Student S3"} <= labels  # the same ids the correction menu shows
    assert intel["overlap_turns"]
    assert intel["speaker_changes"]


def test_corrections_preserve_original_predictions() -> None:
    updated = apply_corrections(
        _result(),
        [{"action": "merge", "speaker_id": "S3", "into_speaker_id": "S2"}],
    )
    assert updated["original_predictions"]["speakers"]
    assert {row["speaker_id"] for row in updated["speakers"]} == {"T1", "S2"}
    assert updated["speaker_review"]["manual_corrections_applied"] is True


def test_video_analysis_skips_when_disabled_or_missing(tmp_path: Path) -> None:
    skipped = analyze_video(None, enabled=False)
    assert skipped["status"] == "skipped"
    missing = analyze_video(tmp_path / "missing.mp4", enabled=True)
    assert missing["status"] in {"missing_video", "unavailable"}
    bad = tmp_path / "broken.mp4"
    bad.write_bytes(b"not a video")
    unreadable = analyze_video(bad, enabled=True)
    assert unreadable["status"] in {"unreadable", "unavailable", "completed"}
    if unreadable["status"] == "completed":
        assert unreadable["speaking_proven"] is False


def test_consent_required_before_upload(client: TestClient) -> None:
    session_id = client.post("/api/sessions", json={"title": "No consent"}).json()["session_id"]
    response = client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("class.wav", b"RIFF", "audio/wav")},
    )
    assert response.status_code == 403


def test_classroom_and_lesson_session_fields(client: TestClient) -> None:
    classroom = client.post("/api/classrooms", json={"name": "Year 8", "subject": "Science", "teacher_name": "Asha"})
    assert classroom.status_code == 200
    classroom_id = classroom.json()["classroom_id"]
    listed = client.get("/api/classrooms").json()["classrooms"]
    assert any(row["classroom_id"] == classroom_id for row in listed)
    created = client.post(
        "/api/sessions",
        json={
            "title": "Mammals",
            "consent_recording": True,
            "classroom_id": classroom_id,
            "subject": "Science",
            "topic": "Whales",
            "key_concepts": ["whale"],
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert body["consent_recording"] is True
    assert body["classroom_id"] == classroom_id
    assert body["topic"] == "Whales"
    assert database_status()["ready"] is True
    assert any(row["session_id"] == body["session_id"] for row in list_session_rows())


def test_persist_analysis_writes_metrics(client: TestClient, tmp_path: Path) -> None:
    created = client.post("/api/sessions", json={"title": "Persist", "consent_recording": True}).json()
    result = _result()
    result["speaker_intelligence"] = build_speaker_intelligence(result)
    result["lesson_analytics"] = analyze_lesson(result, {"topic": "Mammals", "key_concepts": ["whale"]})
    result["video_analytics"] = {"status": "skipped", "visible_person_tracks": []}
    persist_analysis(created["session_id"], result)
    from classroom_analytics.api.db import LessonMetricRow, TalkTimeRow, _SESSION, init_db

    init_db()
    assert _SESSION is not None
    with _SESSION() as session:
        talk = session.get(TalkTimeRow, created["session_id"])
        lesson = session.get(LessonMetricRow, created["session_id"])
        assert talk is not None
        assert talk.teacher_talk_s == 6.0
        assert lesson is not None
        assert lesson.lesson_relevance_pct is not None
