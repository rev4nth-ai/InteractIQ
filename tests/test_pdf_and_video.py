"""Server PDF generation and optional video analysis."""

from __future__ import annotations

from pathlib import Path

import pytest

from fastapi.testclient import TestClient

from pypdf import PdfReader

from classroom_analytics.api.app import app
from classroom_analytics.api.pdf_report import build_pdf
from classroom_analytics.pipeline.video_intel import analyze_video


def test_pdf_uses_persisted_metrics(tmp_path: Path) -> None:
    pdf_path = tmp_path / "report.pdf"
    build_pdf(
        pdf_path,
        {
            "session_id": "abc123",
            "title": "Mammals period",
            "classroom_id": "class-1",
            "subject": "Science",
            "topic": "Mammals",
            "duration_s": 12.0,
            "processing_duration_s": 4.5,
            "asr_model": "nano",
            "device": "cpu",
        },
        {
            "meta": {"duration_s": 12.0, "methods": {"teacher_confidence": 0.8, "teacher_uncertain": False}},
            "metrics": {
                "teacher_talk_s": 6.0,
                "student_talk_s": 3.0,
                "silence_s": 3.0,
                "teacher_talk_pct": 50.0,
                "student_talk_pct": 25.0,
                "silence_pct": 25.0,
                "questions_teacher": 0,
                "questions_student": 1,
            },
            "speakers": [{"speaker_id": "T1", "role": "teacher", "total_speech_s": 6.0}],
            "speaker_intelligence": {
                "profiles": [
                    {"speaker_id": "T1", "anonymous_label": "Teacher", "role": "teacher", "talk_s": 6.0, "turn_count": 1, "uncertain": False}
                ]
            },
            "timeline": [
                {"start_s": 0.0, "end_s": 6.0, "speaker_id": "T1", "role": "teacher"},
                {"start_s": 6.0, "end_s": 12.0, "speaker_id": None, "role": "silence"},
            ],
            "words": [{"text": "Mammals", "start_s": 0.2, "end_s": 0.8}],
            "questions": [{"start_s": 6.2, "asker_role": "student", "text": "What is a mammal?"}],
            "lesson_analytics": {
                "lesson_relevance_pct": 80.0,
                "concept_coverage_pct": 50.0,
                "on_topic_s": 6.0,
                "off_topic_s": 1.0,
                "disclaimer": "not proof of learning",
            },
            "video_analytics": {"enabled": False, "status": "skipped", "reason": "Video analysis is disabled."},
        },
    )
    data = pdf_path.read_bytes()
    assert data.startswith(b"%PDF")
    assert pdf_path.stat().st_size > 500
    text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)
    assert "Mammals" in text
    assert "What is a mammal?" in text


def test_pdf_includes_every_spoken_word(tmp_path: Path) -> None:
    words = [
        {
            "text": f"spoken{index}",
            "start_s": float(index),
            "end_s": float(index) + 0.4,
            "speaker_id": "T1" if index < 60 else "S1",
            "role": "teacher" if index < 60 else "student",
        }
        for index in range(120)
    ]
    words.append(
        {
            "text": "unassigned-closing-remark",
            "start_s": 200.0,
            "end_s": 200.6,
            "speaker_id": "S1",
            "role": "student",
        }
    )
    pdf_path = tmp_path / "full-transcript.pdf"
    build_pdf(
        pdf_path,
        {"session_id": "fullspeech", "title": "Full speech", "duration_s": 201.0},
        {
            "meta": {"duration_s": 201.0},
            "metrics": {
                "teacher_talk_s": 60.0,
                "student_talk_s": 61.0,
                "silence_s": 80.0,
                "questions_teacher": 1,
                "questions_student": 1,
            },
            "speakers": [
                {"speaker_id": "T1", "role": "teacher", "total_speech_s": 60.0},
                {"speaker_id": "S1", "role": "student", "total_speech_s": 61.0},
            ],
            "timeline": [
                {"start_s": 0.0, "end_s": 60.0, "speaker_id": "T1", "role": "teacher"},
                {"start_s": 60.0, "end_s": 120.0, "speaker_id": "S1", "role": "student"},
            ],
            "words": words,
            "questions": [
                {"start_s": 1.0, "asker_role": "teacher", "text": "spoken1?"},
                {"start_s": 61.0, "asker_role": "student", "text": "spoken61?"},
            ],
            "lesson_analytics": {},
            "video_analytics": {"enabled": False, "status": "skipped", "reason": "Video analysis is disabled."},
        },
    )
    text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)
    assert "spoken0" in text
    assert "spoken79" in text
    assert "spoken119" in text
    assert "unassigned-closing-remark" in text
    assert "spoken1?" in text
    assert "spoken61?" in text
    assert "Transcript excerpts" not in text


def test_pdf_endpoint_requires_completed_session(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    client = TestClient(app)
    session_id = client.post("/api/sessions", json={"title": "Draft"}).json()["session_id"]
    response = client.get(f"/api/sessions/{session_id}/report.pdf")
    assert response.status_code == 409


def test_video_missing_file_does_not_claim_speech(tmp_path: Path) -> None:
    result = analyze_video(tmp_path / "missing.mp4", enabled=True)
    assert result["status"] in {"missing_video", "unavailable"}
    assert result.get("speaking_proven") in {None, False}
