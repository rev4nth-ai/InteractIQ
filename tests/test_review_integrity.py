"""Reviewed reports, accuracy scoring, deletion, and retention must stay truthful."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from classroom_analytics.api import db, review_store, sessions, storage, worker
from classroom_analytics.api.app import app
from classroom_analytics.api.speaker_review import reassign_teacher
from classroom_analytics.ground_truth import GroundTruthError, draft_from_prediction, validate_ground_truth
from classroom_analytics.labels_io import GtTurn
from classroom_analytics.pipeline.accuracy_eval import evaluate_ground_truth
from classroom_analytics.pipeline.eval_metrics import compute_der
from classroom_analytics.pipeline.lesson_analytics import analyze_lesson
from classroom_analytics.pipeline.speaker_intelligence import apply_corrections
from classroom_analytics.pipeline.timeline import SpeakerSegment, build_timeline
from classroom_analytics.pipeline.windows import SpeechWindow


def _turn(start: float, end: float, speaker: str | None, role: str) -> dict:
    return {"start_s": start, "end_s": end, "speaker_id": speaker, "role": role}


def _result() -> dict:
    """T 0-10, T 10-20 (really a student), overlap 20-22, S1 22-30, silence 30-32."""
    return {
        "meta": {"recording_id": "r", "duration_s": 32.0, "methods": {}},
        "speakers": [
            {"speaker_id": "T", "role": "teacher", "total_speech_s": 20.0},
            {"speaker_id": "S1", "role": "student", "total_speech_s": 8.0},
        ],
        "timeline": [
            _turn(0, 10, "T", "teacher"),
            _turn(10, 20, "T", "teacher"),
            _turn(20, 22, "OVERLAP", "unknown"),
            _turn(22, 30, "S1", "student"),
            _turn(30, 32, None, "silence"),
        ],
        "words": [
            {"text": "Why?", "start_s": 12.0, "end_s": 12.5, "speaker_id": "T", "role": "teacher"},
            {"text": "both", "start_s": 21.0, "end_s": 21.4, "speaker_id": "UNKNOWN", "role": "unknown"},
        ],
        "questions": [
            {
                "id": "Q1",
                "text": "Why is that?",
                "start_s": 12.0,
                "end_s": 13.0,
                "asker_speaker_id": "T",
                "asker_role": "teacher",
                "question_type": "teacher_question",
                "confidence": 0.82,
                "method": "text",
            }
        ],
        "metrics": {
            "teacher_talk_s": 20.0,
            "student_talk_s": 8.0,
            "silence_s": 2.0,
            "uncertain_s": 2.0,
            "questions_teacher": 1,
            "questions_student": 0,
        },
    }


def _ground_truth(**extra) -> dict:
    return {
        "recording_id": "r",
        "duration_s": 32.0,
        "annotator": "AB",
        "review_status": "verified",
        "turns": [
            {"start_s": 0, "end_s": 10, "speaker_id": "T"},
            {"start_s": 10, "end_s": 20, "speaker_id": "S1"},
            {"start_s": 20, "end_s": 22, "speaker_id": "OVERLAP"},
            {"start_s": 22, "end_s": 30, "speaker_id": "S1"},
            {"start_s": 30, "end_s": 32, "speaker_id": "silence"},
        ],
        **extra,
    }


REASSIGN = {"action": "reassign_turn", "start_s": 10, "end_s": 20, "speaker_id": "S1"}


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    for name in ("INTERACTIQ_DATABASE_URL", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    return TestClient(app)


def _completed(client: TestClient, result: dict | None = None) -> str:
    session_id = client.post("/api/sessions", json={"title": "R", "consent_recording": True}).json()["session_id"]
    folder = sessions.analysis_dir(session_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "result.json").write_text(json.dumps(result or _result()), encoding="utf-8")
    sessions.update_session(session_id, status="completed", stage="report_ready", duration_s=32.0)
    return session_id


def _correct(client: TestClient, session_id: str, *items: dict, **body) -> dict:
    response = client.post(f"/api/sessions/{session_id}/speaker-corrections", json={"corrections": list(items), **body})
    assert response.status_code == 200
    return response.json()


def _report(client: TestClient, session_id: str) -> dict:
    return client.get(f"/api/sessions/{session_id}/report").json()["result"]


# --- corrections


def test_correcting_a_turn_updates_talk_time_and_questions() -> None:
    fixed = apply_corrections(_result(), [REASSIGN])
    assert fixed["metrics"]["teacher_talk_s"] == 10.0
    assert fixed["metrics"]["student_talk_s"] == 18.0
    assert (fixed["metrics"]["questions_teacher"], fixed["metrics"]["questions_student"]) == (0, 1)
    assert fixed["questions"][0]["question_type"] == "student_question"
    assert {s["speaker_id"]: s["total_speech_s"] for s in fixed["speakers"]} == {"T": 10.0, "S1": 18.0}
    assert fixed["original_predictions"]["metrics"]["teacher_talk_s"] == 20.0


def test_correction_never_credits_overlap_to_a_person() -> None:
    fixed = apply_corrections(_result(), [{"action": "set_role", "speaker_id": "S1", "role": "teacher"}])
    assert fixed["metrics"]["teacher_talk_s"] == 28.0  # both teacher clusters, no overlap
    assert fixed["metrics"]["student_talk_s"] == 0.0
    assert fixed["metrics"]["uncertain_s"] == 2.0


def test_marking_a_span_uncertain_does_not_move_metrics() -> None:
    result = _result()
    result["metrics"]["teacher_talk_s"] = 19.2  # teacher-first reports an independent figure
    marked = apply_corrections(result, [{"action": "mark_uncertain", "start_s": 10, "end_s": 20, "speaker_id": "T"}])
    assert marked["metrics"] == result["metrics"]
    assert len(marked["speaker_review"]["uncertain_spans"]) == 1


def test_quiet_windows_do_not_become_a_teacher_first_speaker() -> None:
    from classroom_analytics.pipeline.teacher_first import run_teacher_first

    rng = np.random.default_rng(0)
    axes = np.eye(192)
    windows = [SpeechWindow(i, i * 2.0, i * 2.0 + 1.5) for i in range(40)]
    embeddings = np.stack([axes[0 if i < 30 else 1] + 0.02 * rng.normal(size=192) for i in range(40)])
    embeddings[12:16] = 0.0  # too little voiced audio to embed
    outcome = run_teacher_first(embeddings, windows, duration_s=80.0)
    assert set(outcome.window_labels[12:16].tolist()) == {-1}
    assert all(seg.end_s <= 24.0 or seg.start_s >= 32.0 for seg in outcome.segments)


def test_merge_removes_the_emptied_speaker() -> None:
    fixed = apply_corrections(_result(), [{"action": "merge", "speaker_id": "S1", "into_speaker_id": "T"}])
    assert [s["speaker_id"] for s in fixed["speakers"]] == ["T"]
    assert fixed["metrics"]["teacher_talk_s"] == 28.0
    assert fixed["metrics"]["num_distinct_students"] == 0


def test_saved_corrections_are_applied_exactly_once(client: TestClient) -> None:
    result = _result()
    result["speakers"].append({"speaker_id": "S2", "role": "student", "total_speech_s": 0.0})
    result["timeline"][1] = _turn(10, 20, "S2", "student")
    session_id = _completed(client, result)
    # S1 -> S9, then S2 -> S1. Applying this twice would merge both students.
    _correct(
        client,
        session_id,
        {"action": "relabel", "speaker_id": "S1", "new_speaker_id": "S9"},
        {"action": "relabel", "speaker_id": "S2", "new_speaker_id": "S1"},
    )
    for _ in range(2):
        timeline = _report(client, session_id)["timeline"]
        assert [t["speaker_id"] for t in timeline] == ["T", "S1", "OVERLAP", "S9", None]


def test_corrections_accumulate_and_can_be_reset(client: TestClient) -> None:
    session_id = _completed(client)
    _correct(client, session_id, REASSIGN)
    body = _correct(client, session_id, {"action": "relabel", "speaker_id": "S1", "new_speaker_id": "S4"})
    assert len(body["corrections"]) == 2
    report = _report(client, session_id)
    assert {s["speaker_id"] for s in report["speakers"]} == {"T", "S4"}
    assert report["metrics"]["student_talk_s"] == 18.0
    assert report["participation"]["speakers"][0]["speaker_id"] == "S4"
    _correct(client, session_id, replace=True)
    assert _report(client, session_id)["metrics"]["teacher_talk_s"] == 20.0


def test_session_corrected_before_this_version_keeps_its_edits(client: TestClient) -> None:
    session_id = _completed(client)
    folder = sessions.analysis_dir(session_id)
    review_store.save_reviewed(session_id, apply_corrections(_result(), [REASSIGN]))
    (folder / "corrections.json").write_text(json.dumps({"corrections": [REASSIGN]}), encoding="utf-8")
    assert _report(client, session_id)["metrics"]["student_talk_s"] == 18.0
    _correct(client, session_id, {"action": "relabel", "speaker_id": "S1", "new_speaker_id": "S4"})
    assert _report(client, session_id)["metrics"]["student_talk_s"] == 18.0
    assert review_store.load_automated(session_id)["metrics"]["teacher_talk_s"] == 20.0


# --- microphone review


def test_microphone_agreement_leaves_measurements_alone() -> None:
    reviewed = reassign_teacher(_result(), "T")
    assert reviewed["metrics"] == _result()["metrics"]
    assert reviewed["timeline"] == _result()["timeline"]


def test_microphone_reassignment_keeps_overlap_unattributed() -> None:
    reviewed = reassign_teacher(_result(), "S1")
    assert reviewed["timeline"][2]["role"] == "unknown"
    assert reviewed["words"][1]["role"] == "unknown"
    assert reviewed["metrics"]["teacher_talk_s"] == 8.0
    assert reviewed["metrics"]["student_talk_s"] == 20.0


# --- accuracy


def test_accuracy_is_not_improved_by_correcting_the_report(client: TestClient) -> None:
    session_id = _completed(client)
    assert client.post(f"/api/sessions/{session_id}/ground-truth", json={"annotation": _ground_truth()}).status_code == 200
    before = _report(client, session_id)["evaluation"]
    assert before["diarization"]["der"] > 0.3
    _correct(client, session_id, REASSIGN)
    after = _report(client, session_id)
    assert after["metrics"]["student_talk_s"] == 18.0
    assert after["evaluation"] == before


def test_reviewer_marked_overlap_is_not_a_false_alarm() -> None:
    predicted = _result()
    predicted["timeline"][2] = _turn(20, 22, "T", "teacher")
    scores = evaluate_ground_truth(predicted, _ground_truth())
    assert scores["diarization"]["false_alarm"] == 0.0
    assert scores["unscored_overlap_or_unknown_s"] == 2.0


def test_unedited_copy_of_the_prediction_is_flagged() -> None:
    copy = {**draft_from_prediction(_result(), annotator="AB"), "review_status": "verified"}
    assert evaluate_ground_truth(_result(), copy)["warnings"]
    assert evaluate_ground_truth(_result(), _ground_truth())["warnings"] == []


@pytest.mark.parametrize("change", [{"annotator": " "}, {"turns": []}])
def test_verified_annotation_needs_an_annotator_and_turns(change: dict) -> None:
    with pytest.raises(GroundTruthError):
        validate_ground_truth(_ground_truth(**change))
    validate_ground_truth(_ground_truth(**change, review_status="draft"))


def test_predicted_overlap_cannot_be_matched_to_a_student() -> None:
    pred = [SpeakerSegment("T", 0, 10), SpeakerSegment("OVERLAP", 10, 20)]
    der, parts = compute_der(pred, [GtTurn(0, 10, "T"), GtTurn(10, 20, "S1")], start_s=0, end_s=20)
    assert parts["speaker_error"] == pytest.approx(0.5, abs=0.01)


# --- deletion and retention


def test_deleting_a_session_removes_its_ground_truth(client: TestClient) -> None:
    session_id = _completed(client)
    client.post(f"/api/sessions/{session_id}/ground-truth", json={"annotation": _ground_truth()})
    with db._SESSION() as handle:
        assert handle.get(db.GroundTruthRow, session_id) is not None
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    with db._SESSION() as handle:
        assert handle.get(db.GroundTruthRow, session_id) is None


def _fake_storage(monkeypatch: pytest.MonkeyPatch, status: int, body: dict) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "test-only")
    monkeypatch.setattr(storage.httpx, "delete", lambda *_a, **_k: httpx.Response(status, json=body))


def test_failed_storage_cleanup_is_reported_and_can_be_retried(client: TestClient, monkeypatch) -> None:
    session_id = _completed(client)
    _fake_storage(monkeypatch, 500, {})
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "0")
    response = client.delete(f"/api/sessions/{session_id}")
    assert response.status_code == 502
    assert "not deleted" in response.json()["detail"]
    assert client.get(f"/api/sessions/{session_id}").status_code == 200
    _fake_storage(monkeypatch, 400, {"statusCode": "404", "error": "not_found"})
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200


@pytest.mark.parametrize(("discard", "kept"), [("1", False), ("0", True)])
def test_source_video_retention_follows_the_setting(client, tmp_path, monkeypatch, discard: str, kept: bool) -> None:
    monkeypatch.setenv("INTERACTIQ_DISCARD_SOURCE_VIDEO", discard)
    uploaded: list[str] = []
    monkeypatch.setattr(
        storage, "upload_private_file", lambda kind, *_a: uploaded.append(kind) or {"uploaded": False}
    )
    session_id = _completed(client)
    video = tmp_path / "recording.mp4"
    video.write_bytes(b"footage")
    monkeypatch.setenv("INTERACTIQ_ENABLE_VIDEO", "1")
    sessions.update_session(session_id, analyse_video=True)
    monkeypatch.setattr(worker, "_run_video", lambda *_a: 1 / 0)
    section = worker._video_section(session_id, _result(), video)
    assert section["status"] == "failed"  # a video problem is reported and never ends the audio report
    worker._persist_outputs(session_id, tmp_path / "class.wav", video)
    assert video.exists() is kept
    assert ("video" in uploaded) is kept


# --- load and scale


def test_analyses_wait_for_a_free_slot(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    running, peak, lock = [0], [0], threading.Lock()

    def fake(_session_id: str) -> None:
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1

    monkeypatch.setattr(worker, "_prepare_and_analyze", fake)
    monkeypatch.setattr(worker, "JOB_SLOTS", threading.BoundedSemaphore(1))
    ids = [_completed(client) for _ in range(3)]
    threads = [threading.Thread(target=worker._run_job, args=(session_id,)) for session_id in ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert peak[0] == 1


def test_unreachable_auth_service_is_a_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics.api import auth

    def refuse(*_args, **_kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "test-only")
    monkeypatch.setattr(auth, "_decode_jwt", lambda _token: {"sub": "u"})
    monkeypatch.setattr(auth.httpx, "request", refuse)
    assert client.get("/api/sessions", headers={"Authorization": "Bearer x"}).status_code == 503


def test_timeline_build_stays_fast_for_a_full_class() -> None:
    count = 4800  # 60 minutes at a 0.75 s hop
    windows = [SpeechWindow(i, i * 0.75, i * 0.75 + 1.5) for i in range(count)]
    labels = np.repeat(np.random.default_rng(0).integers(0, 4, size=count // 4 + 1), 4)[:count]
    started = time.perf_counter()
    build_timeline(windows, labels, duration_s=3600.0)
    # About 1 s now. The earlier full scan took minutes.
    assert time.perf_counter() - started < 20.0


def test_duration_check_scales_with_the_recording() -> None:
    from classroom_analytics.pipeline.participation import build_participation

    def check(duration: float, missing: float) -> bool:
        result = {"meta": {"duration_s": duration}, "metrics": {"teacher_talk_s": duration - missing}, "timeline": []}
        return build_participation(result)["duration_reconciliation"]["within_tolerance"]

    assert check(2919.3, 2.15) is True
    assert check(2919.3, 30.0) is False
    assert check(60.0, 2.15) is False


# --- lesson terms


@pytest.mark.parametrize(
    ("text", "concept", "label"),
    [
        ("he said lunch was late", "ai", "off_topic"),
        ("please go outside", "algorithm design", "off_topic"),
        ("AI helps doctors", "ai", "on_topic"),
        ("these algorithms run quickly", "algorithm", "on_topic"),
        ("students learn from data", "machine learning", "related"),
    ],
)
def test_lesson_terms_match_whole_words(text: str, concept: str, label: str) -> None:
    words = [{"text": w, "start_s": i * 0.5, "end_s": i * 0.5 + 0.4} for i, w in enumerate(text.split())]
    result = {"timeline": [_turn(0, 5, "T", "teacher")], "words": words, "questions": []}
    assert analyze_lesson(result, {"key_concepts": [concept]})["segments"][0]["label"] == label
