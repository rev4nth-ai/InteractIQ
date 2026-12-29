"""URL parsing, Drive/YouTube inspect, and session source metadata. No media download."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from classroom_analytics.api.app import app
from classroom_analytics.api.sources import SourceUrlError, parse_drive_url, parse_youtube_url
from classroom_analytics.api.youtube import inspect_youtube_url


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.delenv("INTERACTIQ_GOOGLE_CLIENT_ID", raising=False)
    return TestClient(app)


def _wav_bytes(seconds: float = 1.2, freq: float = 220.0) -> bytes:
    sr = 16000
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False)
    wave = (0.2 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, wave, sr, format="WAV")
    return buf.getvalue()


def test_parse_youtube_and_drive_urls() -> None:
    youtube = parse_youtube_url("https://youtu.be/dQw4w9wgGcQ")
    assert youtube["video_id"] == "dQw4w9wgGcQ"
    drive = parse_drive_url("https://drive.google.com/file/d/1A2B3C4D5E6F7G8H9I0J/view")
    assert drive["file_id"] == "1A2B3C4D5E6F7G8H9I0J"


def test_reject_invalid_urls() -> None:
    with pytest.raises(SourceUrlError):
        parse_youtube_url("https://example.com/watch?v=dQw4w9wgGcQ")
    with pytest.raises(SourceUrlError):
        parse_drive_url("https://example.com/file/d/abc")


def test_config_reports_ingestion_flags(client: TestClient) -> None:
    body = client.get("/api/config").json()
    assert body["youtube_download"] is False
    assert body["google_drive_configured"] is False


def test_create_session_records_source(client: TestClient) -> None:
    created = client.post(
        "/api/sessions",
        json={
            "title": "Drive class",
            "source_type": "google_drive",
            "source_platform": "google_drive",
            "source_url": "https://drive.google.com/file/d/1A2B3C4D5E6F7G8H9I0J/view",
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert body["source_type"] == "google_drive"
    assert body["source_url"].endswith("/view")


def test_youtube_inspect_rejects_invalid_url(client: TestClient) -> None:
    response = client.post("/api/sources/youtube/inspect", json={"url": "https://example.com/video"})
    assert response.status_code == 400


def test_drive_inspect_requires_authorization(client: TestClient) -> None:
    response = client.post(
        "/api/sources/drive/inspect",
        json={"url": "https://drive.google.com/file/d/1A2B3C4D5E6F7G8H9I0J/view"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["authorization_required"] is True
    assert body["public_download_assumed"] is False
    assert body["google_drive_configured"] is False


def test_drive_import_fails_closed_without_oauth(client: TestClient) -> None:
    session_id = client.post("/api/sessions", json={"title": "Drive", "consent_recording": True}).json()["session_id"]
    response = client.post(
        f"/api/sessions/{session_id}/drive",
        json={"file_id": "1A2B3C4D5E6F7G8H9I0J", "access_token": "token-value"},
    )
    assert response.status_code == 503


def test_local_wav_upload_keeps_source_metadata(client: TestClient) -> None:
    session_id = client.post(
        "/api/sessions",
        json={
            "title": "Local",
            "source_type": "local_file",
            "source_platform": "local_file",
            "consent_recording": True,
        },
    ).json()["session_id"]
    uploaded = client.post(
        f"/api/sessions/{session_id}/recording",
        files={"file": ("lesson.wav", _wav_bytes(), "audio/wav")},
    )
    assert uploaded.status_code == 200
    body = uploaded.json()
    assert body["source_type"] == "local_file"
    assert body["original_filename"] == "lesson.wav"


def test_youtube_inspect_uses_oembed(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResponse:
        def read(self) -> bytes:
            return b'{"title":"Classroom lecture","author_name":"Teacher"}'

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *_args, **_kwargs: FakeResponse())
    payload = inspect_youtube_url("https://www.youtube.com/watch?v=dQw4w9wgGcQ")
    assert payload["accessible"] is True
    assert payload["download_permitted"] is False
    assert payload["capture_required"] is True
    assert payload["title"] == "Classroom lecture"
