"""API session, upload, and duplicate-analyze tests. No ASR weights."""

from __future__ import annotations

import io
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from classroom_analytics.api import sessions
from classroom_analytics.api.app import app
from classroom_analytics.api.convert import AudioPrepareError, convert_to_pipeline_wav


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    return TestClient(app)


def _wav_bytes(seconds: float = 1.2, freq: float = 220.0) -> bytes:
    sr = 16000
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False)
    wave = (0.2 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, wave, sr, format="WAV")
    return buf.getvalue()


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    details = client.get("/api/admin/status").json()  # login is off in this file, so anyone is the operator
    assert details["device"] == "cpu"
    assert details["asr_model"] == "nano"


def test_create_and_list_session(client: TestClient) -> None:
    created = client.post("/api/sessions", json={"title": "Period 2"})
    assert created.status_code == 200
    session_id = created.json()["session_id"]
    listed = client.get("/api/sessions").json()["sessions"]
    assert any(row["session_id"] == session_id for row in listed)
    assert "path" not in created.json()


def test_reject_empty_upload(client: TestClient) -> None:
    session_id = client.post("/api/sessions", json={"title": "Empty", "consent_recording": True}).json()["session_id"]
    response = client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("empty.wav", b"", "audio/wav")},
    )
    assert response.status_code == 400


def test_reject_unsupported_type(client: TestClient) -> None:
    session_id = client.post("/api/sessions", json={"title": "Bad", "consent_recording": True}).json()["session_id"]
    response = client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 415


def test_upload_and_duplicate_analyze_guard(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[str] = []

    def fake_job(session_id: str) -> None:
        started.append(session_id)
        time.sleep(0.4)

    monkeypatch.setattr("classroom_analytics.api.worker._run_job", fake_job)
    session_id = client.post("/api/sessions", json={"title": "Upload", "consent_recording": True}).json()["session_id"]
    upload = client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("class.wav", _wav_bytes(), "audio/wav")},
    )
    assert upload.status_code == 200
    first = client.post(f"/api/sessions/{session_id}/analyze")
    second = client.post(f"/api/sessions/{session_id}/analyze")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["status"] == "processing"
    assert second.json()["status"] == "processing"
    deadline = time.time() + 2
    while time.time() < deadline and not started:
        time.sleep(0.05)
    assert started == [session_id]
    again = client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("class.wav", _wav_bytes(), "audio/wav")},
    )
    assert again.status_code == 409


def test_status_and_missing_report(client: TestClient) -> None:
    session_id = client.post("/api/sessions", json={"title": "Status"}).json()["session_id"]
    status = client.get(f"/api/sessions/{session_id}/status")
    assert status.status_code == 200
    assert status.json()["status"] == "created"
    report = client.get(f"/api/sessions/{session_id}/report")
    assert report.status_code == 409


def test_delete_session_removes_recording(client: TestClient, tmp_path: Path) -> None:
    session_id = client.post("/api/sessions", json={"title": "Delete me", "consent_recording": True}).json()["session_id"]
    client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("class.wav", _wav_bytes(), "audio/wav")},
    )
    deleted = client.delete(f"/api/sessions/{session_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/sessions/{session_id}").status_code == 404
    assert not (tmp_path / "sessions" / session_id).exists()


def test_convert_rejects_silent_audio(tmp_path: Path) -> None:
    silent = tmp_path / "silent.wav"
    sf.write(str(silent), np.zeros(16000, dtype=np.float32), 16000)
    with pytest.raises(AudioPrepareError):
        convert_to_pipeline_wav(silent, tmp_path / "out.wav")


def test_convert_rejects_severe_clipping(tmp_path: Path) -> None:
    clipped = tmp_path / "clipped.wav"
    wave = np.ones(16000, dtype=np.float32)
    sf.write(str(clipped), wave, 16000)
    with pytest.raises(AudioPrepareError):
        convert_to_pipeline_wav(clipped, tmp_path / "out.wav")


def test_upload_accepts_optional_mic_reference(client: TestClient) -> None:
    session_id = client.post("/api/sessions", json={"title": "Dual", "consent_recording": True}).json()["session_id"]
    response = client.post(
        f"/api/sessions/{session_id}/recording",
        files={
            "file": ("class.wav", _wav_bytes(), "audio/wav"),
            "mic": ("teacher-mic.wav", _wav_bytes(freq=330.0), "audio/wav"),
        },
    )
    assert response.status_code == 200
    assert response.json()["mic_reference_bytes"] > 0


def test_convert_accepts_tone(tmp_path: Path) -> None:
    src = tmp_path / "tone.wav"
    src.write_bytes(_wav_bytes())
    info = convert_to_pipeline_wav(src, tmp_path / "out.wav")
    assert info["sample_rate_hz"] == 16000
    assert float(info["duration_s"]) >= 1.0


def test_worker_marks_failure_without_losing_metadata(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = client.post("/api/sessions", json={"title": "Fail path", "consent_recording": True}).json()["session_id"]
    client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("class.wav", _wav_bytes(), "audio/wav")},
    )

    def boom(*_args, **_kwargs):
        raise RuntimeError("pipeline unavailable")

    monkeypatch.setattr("classroom_analytics.api.worker.convert_to_pipeline_wav", boom)
    started = client.post(f"/api/sessions/{session_id}/analyze")
    assert started.status_code == 200
    deadline = time.time() + 5
    status = {}
    while time.time() < deadline:
        status = client.get(f"/api/sessions/{session_id}/status").json()
        if status["status"] == "failed":
            break
        time.sleep(0.1)
    assert status["status"] == "failed"
    assert status["title"] == "Fail path"
    assert status["error"]
