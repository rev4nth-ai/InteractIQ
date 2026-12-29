"""Annotation: private clips, drafts, repeat analysis, retention, and scoring from the command line."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
import soundfile as sf
from typer.testing import CliRunner

from classroom_analytics.api import retention, sessions, worker
from classroom_analytics.cli import app as cli
from tests.test_learning_platform import ADMIN, OTHER, OWNER, REVIEWER, _join, api, room  # noqa: F401 - fixtures
from tests.test_report_numbers import _annotation, _result


@pytest.fixture()
def recorded(api, room: str) -> str:
    """A finished session of 100 seconds in which sample n has the value n // 160."""
    session_id = api(OWNER, "POST", "/sessions", json={"title": "Biology", "consent_recording": True, "classroom_id": room, "topic": "Cells"}).json()["session_id"]
    folder = sessions.session_dir(session_id)
    (folder / "audio").mkdir()
    sf.write(folder / "audio" / "class_16k_mono.wav", (np.arange(1_600_000) // 160).astype(np.int16), 16000, subtype="PCM_16")
    analysis = sessions.analysis_dir(session_id)
    analysis.mkdir(parents=True)
    (analysis / "result.json").write_text(json.dumps(_result()), encoding="utf-8")
    sessions.update_session(session_id, status="completed", duration_s=100.0)
    return session_id


def test_a_clip_is_exactly_the_part_asked_for(api, recorded: str) -> None:
    response = api(OWNER, "GET", f"/sessions/{recorded}/audio?start_s=10&end_s=12.5")
    samples, rate = sf.read(io.BytesIO(response.content), dtype="int16")
    assert (rate, len(samples), samples[0], samples[-1]) == (16000, 40000, 1000, 1249)
    assert response.headers["cache-control"] == "no-store"
    assert len(sf.read(io.BytesIO(api(OWNER, "GET", f"/sessions/{recorded}/audio?start_s=99&end_s=140").content))[0]) == 16000


def test_class_audio_is_private_and_listening_is_logged(api, room: str, recorded: str) -> None:
    path = f"/sessions/{recorded}/audio?start_s=0&end_s=5"
    assert api(OTHER, "GET", path).status_code == 403
    _join(api, OWNER, f"/classrooms/{room}", REVIEWER, "reviewer")
    for _ in range(3):
        assert api(REVIEWER, "GET", path).status_code == 200
    heard = [a for a in api(ADMIN, "GET", "/admin/activity").json()["activity"] if a["action"] == "listen"]
    assert [(a["email"], a["object_id"]) for a in heard] == [(REVIEWER["email"], recorded)]
    assert api(OWNER, "GET", f"/sessions/{recorded}/audio?start_s=0&end_s=61").status_code == 422
    (sessions.session_dir(recorded) / "audio" / "class_16k_mono.wav").unlink()
    assert api(OWNER, "GET", path).status_code == 404


def test_a_draft_can_start_blank_or_from_the_result(api, recorded: str) -> None:
    filled = api(OWNER, "GET", f"/sessions/{recorded}/ground-truth").json()
    blank = api(OWNER, "GET", f"/sessions/{recorded}/ground-truth?blank=1").json()
    assert (filled["ground_truth"]["started_from"], len(filled["ground_truth"]["turns"])) == ("prediction", 3)
    assert (blank["ground_truth"]["started_from"], blank["ground_truth"]["turns"]) == ("blank", [])
    assert blank["ground_truth"]["duration_s"] == 100.0


def test_verified_work_survives_a_later_save(api, recorded: str) -> None:
    path = f"/sessions/{recorded}/ground-truth"
    before = (sessions.analysis_dir(recorded) / "result.json").read_bytes()
    saved = api(OWNER, "POST", path, json={"annotation": _annotation([(0, 70, "T"), (70, 90, "S1")])}).json()
    assert saved["evaluation"]["available"] is True
    api(OWNER, "POST", path, json={"annotation": _annotation([(0, 5, "T")], review_status="draft")})
    folder = sessions.analysis_dir(recorded)
    assert len(json.loads((folder / "ground_truth.verified-1.json").read_text(encoding="utf-8"))["turns"]) == 2
    assert (folder / "result.json").read_bytes() == before
    for bad in ({"turns": "x"}, {"turns": [5]}, {"turns": [{"start_s": None}]}):
        assert api(OWNER, "POST", path, json={"annotation": {**_annotation([]), **bad}}).status_code == 422


def test_a_repeat_analysis_is_a_separate_session(api, room: str, recorded: str, monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[str] = []
    monkeypatch.setattr(worker, "start_analysis", lambda session_id: started.append(session_id) or sessions.public_session(sessions.read_session(session_id)))
    api(OWNER, "POST", f"/sessions/{recorded}/ground-truth", json={"annotation": _annotation([(0, 70, "T")])})
    before = {p.name: p.read_bytes() for p in sessions.analysis_dir(recorded).iterdir()}
    again = api(OWNER, "POST", f"/sessions/{recorded}/reanalyse").json()
    assert (again["reanalysis_of"], again["title"], again["topic"]) == (recorded, "Biology (analysed again)", "Cells")
    assert started == [again["session_id"]] and worker._original_upload(again["session_id"]) is None
    assert (sessions.session_dir(again["session_id"]) / "audio" / "class_16k_mono.wav").is_file()
    assert (sessions.analysis_dir(again["session_id"]) / "ground_truth.json").is_file()
    assert {p.name: p.read_bytes() for p in sessions.analysis_dir(recorded).iterdir()} == before
    # The same class must not be counted twice.
    (sessions.analysis_dir(again["session_id"]) / "result.json").write_text(json.dumps(_result()), encoding="utf-8")
    sessions.update_session(again["session_id"], status="completed")
    assert api(OWNER, "GET", f"/classrooms/{room}/insights").json()["sessions_analysed"] == 1
    assert api(OTHER, "POST", f"/sessions/{recorded}/reanalyse").status_code == 403


def test_old_recordings_are_removed_only_when_told_to(api, recorded: str, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    sessions.update_session(recorded, created_at=(datetime.now(timezone.utc) - timedelta(days=100)).isoformat())
    fresh = api(OWNER, "POST", "/sessions", json={"title": "Fresh", "consent_recording": True}).json()["session_id"]
    sessions.update_session(fresh, status="completed")
    audio = sessions.session_dir(recorded) / "audio" / "class_16k_mono.wav"
    monkeypatch.setattr("sys.argv", ["retention", "--days", "90"])
    retention.main()
    assert audio.is_file() and "would delete" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["retention", "--days", "90", "--apply"])
    retention.main()
    assert not audio.exists()
    assert api(OWNER, "GET", f"/sessions/{recorded}/report").status_code == 200  # the report stays
    assert retention.due(90) == []


def test_media_stays_listed_if_storage_refuses(api, recorded: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sessions.update_session(recorded, audio_object_key="k")
    monkeypatch.setattr(retention, "delete_private_object", lambda *_a: {"deleted": False, "missing": False, "status": 500})
    assert retention.remove_media(recorded) is False
    assert (sessions.session_dir(recorded) / "audio" / "class_16k_mono.wav").is_file()


def test_scoring_from_the_command_line(tmp_path) -> None:
    result, notes, transcript = tmp_path / "result.json", tmp_path / "notes.json", tmp_path / "class.txt"
    result.write_text(json.dumps(_result()), encoding="utf-8")
    notes.write_text(json.dumps(_annotation([(0, 70, "T"), (70, 90, "S1"), (90, 100, "S2")])), encoding="utf-8")
    transcript.write_text("TEACHER: What is this?\nSTUDENT: A cell.", encoding="utf-8")
    scored = CliRunner().invoke(cli, ["score-annotation", str(result), str(notes)])
    assert json.loads(scored.stdout)["diarization"]["der"] == 0.0
    scored = CliRunner().invoke(cli, ["score-transcript", str(result), str(transcript)])
    assert json.loads(scored.stdout)["speakers"]["student_words_found"] == 1.0
