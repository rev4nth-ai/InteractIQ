"""Ground-truth workflow and accuracy evaluator tests.

Synthetic fixtures check scoring contracts. They are not real-classroom accuracy.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from classroom_analytics.api import sessions
from classroom_analytics.api.app import app
from classroom_analytics.ground_truth import draft_from_prediction, save_ground_truth, validate_ground_truth
from classroom_analytics.pipeline.accuracy_eval import evaluate_ground_truth, word_error_rate


def _verified_doc() -> dict:
    return {
        "recording_id": "eval_demo",
        "duration_s": 6.0,
        "annotation_version": "1.0",
        "annotator": "AB",
        "review_status": "verified",
        "speakers": [{"speaker_id": "T", "role": "teacher"}, {"speaker_id": "S1", "role": "student"}],
        "turns": [
            {"start_s": 0.0, "end_s": 3.0, "speaker_id": "T", "overlap": False, "transcript": "What is AI?", "question": True, "review_status": "verified"},
            {"start_s": 3.0, "end_s": 5.0, "speaker_id": "S1", "overlap": False, "transcript": "AI is software.", "question": False, "review_status": "verified"},
            {"start_s": 5.0, "end_s": 6.0, "speaker_id": "silence", "overlap": False, "transcript": "", "question": False, "review_status": "verified"},
        ],
        "words": [
            {"text": "What", "start_s": 0.1, "end_s": 0.4},
            {"text": "is", "start_s": 0.4, "end_s": 0.6},
            {"text": "AI?", "start_s": 0.6, "end_s": 1.0},
        ],
        "questions": [
            {"start_s": 0.1, "end_s": 1.0, "speaker_id": "T", "text": "What is AI?", "question_status": "question"}
        ],
        "lesson_segments": [
            {"start_s": 0.0, "end_s": 3.0, "label": "on_topic", "concepts": ["artificial intelligence"]}
        ],
    }


def _result() -> dict:
    return {
        "meta": {"recording_id": "eval_demo", "duration_s": 6.0},
        "speakers": [
            {"speaker_id": "T", "role": "teacher", "total_speech_s": 3.0},
            {"speaker_id": "S1", "role": "student", "total_speech_s": 2.0},
        ],
        "timeline": [
            {"start_s": 0.0, "end_s": 3.0, "speaker_id": "T", "role": "teacher"},
            {"start_s": 3.0, "end_s": 5.0, "speaker_id": "S1", "role": "student"},
            {"start_s": 5.0, "end_s": 6.0, "speaker_id": None, "role": "silence"},
        ],
        "words": [
            {"text": "What", "start_s": 0.1, "end_s": 0.4},
            {"text": "is", "start_s": 0.4, "end_s": 0.6},
            {"text": "AI?", "start_s": 0.6, "end_s": 1.0},
        ],
        "questions": [
            {"start_s": 0.1, "end_s": 1.0, "asker_role": "teacher", "text": "What is AI?"}
        ],
        "metrics": {"teacher_talk_s": 3.0, "student_talk_s": 2.0, "silence_s": 1.0, "uncertain_s": 0.0},
        "lesson_analytics": {
            "segments": [
                {"start_s": 0.0, "end_s": 3.0, "label": "on_topic", "matched_concepts": ["artificial intelligence"]}
            ]
        },
    }


def test_draft_ground_truth_is_not_scored() -> None:
    draft = draft_from_prediction(_result())
    report = evaluate_ground_truth(_result(), draft)
    assert report["available"] is False
    assert "withheld" in report["reason"]


def test_verified_ground_truth_scores_and_maps_speakers() -> None:
    report = evaluate_ground_truth(_result(), _verified_doc())
    assert report["available"] is True
    assert report["diarization"]["der"] < 0.2
    assert report["diarization"]["speaker_count_correct"] is True
    assert report["transcription"]["wer"] == 0.0
    assert report["talk_time"]["teacher_abs_error_s"] == 0.0
    assert report["questions"]["teacher"]["f1"] == 1.0
    assert report["lesson"]["on_topic"]["recall"] == 1.0


def test_wer_counts_edit_operations() -> None:
    scores = word_error_rate(["a", "b", "c"], ["a", "x", "c", "d"])
    assert scores["substitutions"] == 1
    assert scores["insertions"] == 1
    assert scores["wer"] == 2 / 3


def test_ground_truth_save_does_not_rewrite_result(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.delenv("INTERACTIQ_DATABASE_URL", raising=False)
    client = TestClient(app)
    session_id = client.post("/api/sessions", json={"title": "GT", "consent_recording": True}).json()["session_id"]
    analysis = sessions.analysis_dir(session_id)
    analysis.mkdir(parents=True, exist_ok=True)
    original = _result()
    original["meta"]["recording_id"] = session_id
    (analysis / "result.json").write_text(json.dumps(original), encoding="utf-8")
    sessions.update_session(session_id, status="completed", stage="report_ready", duration_s=6.0)
    payload = _verified_doc()
    payload["recording_id"] = session_id
    response = client.post(f"/api/sessions/{session_id}/ground-truth", json={"annotation": payload})
    assert response.status_code == 200
    saved = json.loads((analysis / "result.json").read_text(encoding="utf-8"))
    assert saved["speakers"][0]["speaker_id"] == "T"
    assert (analysis / "ground_truth.json").is_file()
    report = client.get(f"/api/sessions/{session_id}/report").json()
    assert report["result"]["evaluation"]["available"] is True
    assert report["result"]["human_verification"]["status"] == "verified"


def test_invalid_ground_truth_is_rejected() -> None:
    try:
        validate_ground_truth({"recording_id": "x", "duration_s": 2, "review_status": "verified", "turns": [{"start_s": 1, "end_s": 0.5, "speaker_id": "T"}]})
        raise AssertionError("expected validation error")
    except Exception as exc:
        assert "time range" in str(exc)


def test_save_ground_truth_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "ground_truth.json"
    saved = save_ground_truth(path, _verified_doc())
    assert saved["review_status"] == "verified"
    assert path.is_file()
