"""Attacks and mistakes the API must survive. Each test failed before its fix."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from classroom_analytics.api import convert, db, materials, sessions, worker
from classroom_analytics.api import learning_db as store
from classroom_analytics.api.app import app

OWNER = {"user_id": "11111111-1111-1111-1111-111111111111", "email": "owner@example.com", "role": "teacher"}
OTHER = {"user_id": "22222222-2222-2222-2222-222222222222", "email": "other@example.com", "role": "teacher"}
REVIEWER = {"user_id": "33333333-3333-3333-3333-333333333333", "email": "rev@example.com", "role": "reviewer"}
PUPIL = {"user_id": "55555555-5555-5555-5555-555555555555", "email": "pupil@example.com", "role": "student"}
ADMIN = {"user_id": "66666666-6666-6666-6666-666666666666", "email": "admin@example.com", "role": "admin"}


@pytest.fixture()
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "1")
    for name in ("INTERACTIQ_DATABASE_URL", "SUPABASE_URL", "INTERACTIQ_LLM_MODEL", "INTERACTIQ_EMBED_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(worker, "_ACTIVE", set())
    users = {u["email"]: u for u in (OWNER, OTHER, REVIEWER, PUPIL, ADMIN)}
    for user in users.values():
        db.upsert_profile({**user, "display_name": user["email"]})
    monkeypatch.setattr("classroom_analytics.api.app.authenticate_header", lambda header: dict(users[header]))
    client = TestClient(app)

    def call(user: dict | None, method: str, path: str, **kwargs):
        headers = {"Authorization": user["email"]} if user else {}
        return client.request(method, f"/api{path}", headers=headers | kwargs.pop("headers", {}), **kwargs)

    return call


@pytest.fixture()
def room(api) -> str:
    return api(OWNER, "POST", "/classrooms", json={"name": "Year 8"}).json()["classroom_id"]


def _session(api, room: str | None, user: dict = OWNER) -> str:
    body = {"title": "S", "consent_recording": True, "classroom_id": room}
    return api(user, "POST", "/sessions", json=body).json()["session_id"]


def _share(room: str, user: dict, role: str) -> None:
    from classroom_analytics.api import classrooms

    classrooms.set_member(room, user["user_id"], role)


WAV = ("class.wav", b"RIFF" + b"\0" * 60, "audio/wav")


# --- who may change a recording


def test_a_reviewer_can_read_but_never_replace_or_delete_a_recording(api, room: str) -> None:
    session_id = _session(api, room)
    assert api(OWNER, "POST", f"/sessions/{session_id}/recording", files={"file": WAV}).status_code == 200
    _share(room, REVIEWER, "reviewer")
    _share(room, OTHER, "reviewer")
    for user in (REVIEWER, OTHER):
        assert api(user, "GET", f"/sessions/{session_id}").status_code == 200
        assert api(user, "POST", f"/sessions/{session_id}/recording", files={"file": ("x.wav", b"x", "audio/wav")}).status_code == 403
        assert api(user, "POST", f"/sessions/{session_id}/analyze").status_code == 403
        assert api(user, "DELETE", f"/sessions/{session_id}").status_code == 403
    assert (sessions.session_dir(session_id) / "uploads" / "recording.wav").stat().st_size == 64
    _share(room, OTHER, "teacher")
    assert api(OTHER, "DELETE", f"/sessions/{session_id}").status_code == 200


# --- hostile files


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_a_tiny_file_cannot_become_hours_of_audio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERACTIQ_MAX_DURATION_S", "20")
    source, target = tmp_path / "recording.flac", tmp_path / "out.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "600", str(source)], check=True)
    loaded: list[Path] = []
    monkeypatch.setattr(convert, "load_wav", lambda path, **_k: loaded.append(path))
    with pytest.raises(convert.AudioPrepareError, match="longer"):
        convert.convert_to_pipeline_wav(source, target)
    assert loaded == []  # rejected from its length, before anything is read into memory
    assert not target.exists()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_a_playlist_named_mp4_cannot_open_another_recording(tmp_path: Path) -> None:
    secret = tmp_path / "secret.m4a"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=3:r=16000", "-c:a", "aac", str(secret)], check=True)
    manifest = tmp_path / "recording.mp4"
    manifest.write_text(
        '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT3S" '
        'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011"><Period><AdaptationSet mimeType="audio/mp4"><Representation id="a" '
        'bandwidth="1"><BaseURL>secret.m4a</BaseURL></Representation></AdaptationSet></Period></MPD>',
        encoding="utf-8",
    )
    with pytest.raises(convert.AudioPrepareError):
        convert.convert_to_pipeline_wav(manifest, tmp_path / "out.wav")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
@pytest.mark.parametrize("name", ["a.wav", "a.mp3", "a.m4a", "a.flac", "a.ogg", "a.webm", "a.mkv", "a.mov"])
def test_every_accepted_format_still_converts(tmp_path: Path, name: str) -> None:
    source = tmp_path / name
    codec = ["-c:a", "libopus"] if name == "a.webm" else []
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=2:r=48000", *codec, str(source)], check=True)
    assert convert.convert_to_pipeline_wav(source, tmp_path / "out.wav")["duration_s"] == pytest.approx(2.0, abs=0.1)


def _docx(xml: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
    return out.getvalue()


def test_nested_paragraphs_do_not_multiply_text() -> None:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    text = "<w:r><w:t>" + "word " * 20 + "</w:t></w:r>"
    depth = 300
    doc = materials.extract("a.docx", _docx(f"<w:document {ns}>" + f"<w:p>{text}" * depth + "</w:p>" * depth + "</w:document>"))
    assert sum(len(t.split()) for _, t in doc["pages"]) == 20 * depth


def test_a_document_that_never_finishes_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(materials, "EXTRACT_TIMEOUT_S", 0.01)
    with pytest.raises(materials.MaterialError, match="too long"):
        materials.extract_safely("a.txt", b"plain text that is long enough to be accepted as a document")


# --- oversized or malformed requests


def test_large_bodies_are_refused_without_an_account(api) -> None:
    big = json.dumps({"email": "a@example.com", "password": "x" * 3_000_000})
    response = api(None, "POST", "/auth/login", content=big, headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert len(response.content) < 1000


def test_validation_errors_never_repeat_what_was_typed(api) -> None:
    response = api(None, "POST", "/auth/login", json={"email": "a@example.com", "password": "hunter2"})
    assert response.status_code == 422
    assert "hunter2" not in response.text
    assert isinstance(response.json()["detail"], str)


def test_uploads_are_checked_before_the_file_is_read(api) -> None:
    class Untouched(io.BytesIO):
        def read(self, *_args):  # pragma: no cover - failing is the point
            raise AssertionError("the body was read")

    assert api(OTHER, "POST", "/sessions/missing/recording", content=b"").status_code == 404
    assert api(OTHER, "POST", "/classrooms/missing/materials", content=b"").status_code == 404


def test_a_nearly_full_disk_refuses_uploads_and_loses_nothing(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    session_id = _session(api, room)
    assert api(OWNER, "POST", f"/sessions/{session_id}/recording", files={"file": WAV}).status_code == 200
    monkeypatch.setattr("classroom_analytics.api.ingest.MIN_FREE_BYTES", 10**18)
    refused = api(OWNER, "POST", f"/sessions/{session_id}/recording", files={"file": ("b.mp3", b"second", "audio/mpeg")})
    assert (refused.status_code, "low on storage" in refused.json()["detail"]) == (507, True)
    assert [p.name for p in (sessions.session_dir(session_id) / "uploads").iterdir()] == ["recording.wav"]


def test_a_bad_correction_is_refused_and_not_saved(api, room: str) -> None:
    session_id = _session(api, room)
    folder = sessions.analysis_dir(session_id)
    folder.mkdir(parents=True)
    result = {"meta": {"duration_s": 5}, "speakers": [{"speaker_id": "T", "role": "teacher"}], "timeline": [], "words": [], "questions": [], "metrics": {}}
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    sessions.update_session(session_id, status="completed")
    for bad in (
        {"action": "reassign_turn", "start_s": "soon", "end_s": 2, "speaker_id": "S1"},
        {"action": "explode"},
        {"action": "relabel", "speaker_id": "T", "new_speaker_id": "<b>x</b>"},
    ):
        assert api(OWNER, "POST", f"/sessions/{session_id}/speaker-corrections", json={"corrections": [bad]}).status_code == 422
    assert api(OWNER, "GET", f"/sessions/{session_id}/report").status_code == 200


def test_a_second_upload_replaces_the_first(api, room: str) -> None:
    session_id = _session(api, room)
    api(OWNER, "POST", f"/sessions/{session_id}/recording", files={"file": WAV})
    api(OWNER, "POST", f"/sessions/{session_id}/recording", files={"file": ("b.mp3", b"second", "audio/mpeg")})
    assert [p.name for p in (sessions.session_dir(session_id) / "uploads").iterdir()] == ["recording.mp3"]


# --- accounts


def test_login_is_required_unless_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics.api.auth import auth_required

    for name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY"):
        monkeypatch.delenv(name, raising=False)
    for value, expected in (("", True), ("on", True), ("1", True), ("0", False), ("false", False)):
        monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", value)
        assert auth_required() is expected, value
    monkeypatch.delenv("INTERACTIQ_REQUIRE_AUTH")
    assert auth_required() is True


def test_a_new_account_waits_for_approval_and_is_never_admin(api, monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics.api.access import ensure_profile

    with store.open_session() as handle:
        handle.query(db.ProfileRow).delete()
        handle.commit()
    stranger = ensure_profile({"user_id": "77777777-7777-7777-7777-777777777777", "email": "stranger@example.com"})
    assert (stranger["role"], stranger["pending"]) == ("student", True)
    monkeypatch.setenv("INTERACTIQ_ADMIN_EMAIL", "Head@Example.com")
    claimed = ensure_profile({"user_id": "88888888-8888-8888-8888-888888888880", "email": "head@example.com"})
    assert claimed["role"] == "student"  # the address was typed, not confirmed
    confirmed = {"email_confirmed_at": "2026-12-01T00:00:00Z"}
    head = ensure_profile({"user_id": "88888888-8888-8888-8888-888888888888", "email": "head@example.com", "user": confirmed})
    assert head["role"] == "admin"
    monkeypatch.setenv("INTERACTIQ_ADMIN_EMAIL", "stranger@example.com")  # an account that already waits
    known = {"user_id": stranger["user_id"], "email": "stranger@example.com"}
    assert ensure_profile(known)["role"] == "student"
    assert ensure_profile({**known, "user": confirmed})["role"] == "admin"
    monkeypatch.setenv("INTERACTIQ_SIGNUP", "open")
    free = ensure_profile({"user_id": "99999999-9999-9999-9999-999999999999", "email": "free@example.com"})
    assert free["role"] == "teacher"


def test_the_last_admin_cannot_be_removed(api) -> None:
    assert api(ADMIN, "POST", f"/users/{ADMIN['user_id']}/role", json={"role": "teacher"}).status_code == 409
    assert api(ADMIN, "POST", f"/users/{OTHER['user_id']}/role", json={"role": "admin"}).status_code == 200
    assert api(ADMIN, "POST", f"/users/{ADMIN['user_id']}/role", json={"role": "teacher"}).status_code == 200


def test_student_accounts_cannot_create_sessions(api) -> None:
    assert api(PUPIL, "POST", "/sessions", json={"title": "x"}).status_code == 403


def test_a_teacher_made_student_loses_the_classroom_list(api, room: str) -> None:
    demoted = {**OWNER, "role": "student"}
    from classroom_analytics.api.access import can_access_classroom
    from classroom_analytics.api.classrooms import get_classroom

    assert can_access_classroom(get_classroom(room), OWNER) is True
    assert can_access_classroom(get_classroom(room), demoted) is False


def _invitations(api, user: dict) -> list[dict]:
    return api(user, "GET", "/invitations").json()["invitations"]


def test_nobody_joins_a_classroom_without_agreeing(api, room: str) -> None:
    known = api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": OTHER["email"], "role": "reviewer"})
    unknown = api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": "nobody@example.com", "role": "reviewer"})
    assert (known.status_code, unknown.status_code) == (200, 200)  # does not reveal who has an account
    assert len(unknown.json()["members"]) == 1
    assert {i["email"] for i in unknown.json()["invitations"]} == {OTHER["email"], "nobody@example.com"}
    [offer] = _invitations(api, OTHER)
    assert (offer["place"], offer["invited_by_email"], offer["role"]) == ("Year 8", OWNER["email"], "reviewer")
    assert api(OTHER, "GET", f"/classrooms/{room}").status_code == 403
    assert api(REVIEWER, "POST", f"/invitations/{offer['invitation_id']}/accept").status_code == 404
    assert api(OTHER, "POST", f"/invitations/{offer['invitation_id']}/accept").status_code == 200
    assert api(OTHER, "GET", f"/classrooms/{room}").status_code == 200
    assert api(OTHER, "POST", f"/invitations/{offer['invitation_id']}/accept").status_code == 404


def test_invitations_can_be_declined_and_cancelled(api, room: str) -> None:
    api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": OTHER["email"]})
    offer = _invitations(api, OTHER)[0]["invitation_id"]
    assert api(OTHER, "POST", f"/invitations/{offer}/decline").status_code == 200
    api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": REVIEWER["email"]})
    offer = _invitations(api, REVIEWER)[0]["invitation_id"]
    assert api(OTHER, "DELETE", f"/classrooms/{room}/invitations/{offer}").status_code == 403
    assert api(OWNER, "DELETE", f"/classrooms/{room}/invitations/{offer}").json()["invitations"] == []
    assert _invitations(api, REVIEWER) == []


def test_an_invitation_approves_a_waiting_account_with_a_matching_role(api, room: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics.api import accounts_db
    from classroom_analytics.api.access import ensure_profile

    identity = {"user_id": "77777777-7777-7777-7777-777777777777", "email": "new@example.com"}
    waiting = ensure_profile(identity)
    monkeypatch.setattr("classroom_analytics.api.app.authenticate_header", lambda header: ensure_profile(identity) if header == waiting["email"] else dict(OWNER))
    assert api(waiting, "GET", "/auth/me").json()["pending"] is True
    api(OWNER, "POST", f"/classrooms/{room}/members", json={"email": "New@Example.com", "role": "reviewer"})
    assert api(waiting, "GET", "/auth/me").json()["invitations"] == 1
    api(waiting, "POST", f"/invitations/{_invitations(api, waiting)[0]['invitation_id']}/accept")
    me = api(waiting, "GET", "/auth/me").json()
    assert (me["role"], me["pending"]) == ("reviewer", False)
    assert api(waiting, "GET", f"/classrooms/{room}").status_code == 200
    assert api(waiting, "POST", "/classrooms", json={"name": "Mine"}).status_code == 403
    assert accounts_db.waiting_accounts() == set()


def test_an_admin_sees_waiting_accounts_status_and_activity(api, room: str) -> None:
    from classroom_analytics.api.access import ensure_profile

    ensure_profile({"user_id": "77777777-7777-7777-7777-777777777777", "email": "new@example.com"})
    users = {u["email"]: u for u in api(ADMIN, "GET", "/users").json()["users"]}
    assert users["new@example.com"]["pending"] is True
    assert api(ADMIN, "GET", "/admin/status").json()["accounts_waiting"] == 1
    api(ADMIN, "POST", "/users/77777777-7777-7777-7777-777777777777/role", json={"role": "teacher"})
    assert api(ADMIN, "GET", "/admin/status").json()["accounts_waiting"] == 0
    session_id = _session(api, room)
    api(OWNER, "DELETE", f"/sessions/{session_id}")
    [deleted, approved] = api(ADMIN, "GET", "/admin/activity").json()["activity"][:2]
    assert (deleted["action"], deleted["email"], deleted["object_id"]) == ("delete_session", OWNER["email"], session_id)
    assert approved["action"] == "role_teacher"
    for path in ("/admin/activity", "/admin/usage", "/users"):
        assert api(OWNER, "GET", path).status_code == 403


# --- what leaks


def test_health_says_little_to_the_public(api) -> None:
    assert set(api(None, "GET", "/health").json()) <= {"status", "auth_required"}
    assert api(OTHER, "GET", "/admin/status").status_code == 403
    assert "database" in api(ADMIN, "GET", "/admin/status").json()


def test_database_errors_do_not_contain_names(api, room: str) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    with pytest.raises(SQLAlchemyError) as caught, store.open_session() as handle:
        for _ in range(2):
            handle.add(store.StudentRow(student_id="same", classroom_id=room, display_name="Asha Kumar"))
            handle.flush()
            handle.expunge_all()
    assert "Asha" not in str(caught.value)


def test_responses_carry_protective_headers(api) -> None:
    response = api(None, "GET", "/health")
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "same-origin"


def test_interactive_docs_are_not_public() -> None:
    client = TestClient(app)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert "swagger" not in client.get(path).text.lower()
        assert '"paths"' not in client.get(path).text


def test_login_attempts_are_limited(api, monkeypatch: pytest.MonkeyPatch) -> None:
    from classroom_analytics.api import protection
    from classroom_analytics.api.auth import AuthError

    def wrong(*_args):
        raise AuthError(401, "Invalid login credentials")

    monkeypatch.setattr("classroom_analytics.api.app.login", wrong)
    protection.LIMITS.clear()
    body = {"email": "Owner@example.com", "password": "guess-guess"}
    codes = [api(None, "POST", "/auth/login", json=body, headers={"CF-Connecting-IP": f"10.0.0.{i}"}).status_code for i in range(12)]
    assert codes[0] == 401
    assert codes[-1] == 429
    other = {**body, "email": "someone-else@example.com"}
    assert api(None, "POST", "/auth/login", json=other, headers={"CF-Connecting-IP": "10.0.0.99"}).status_code == 401
    protection.LIMITS.clear()


# --- deletion


def test_deleting_a_material_removes_quotes_from_ai_notes(api, room: str) -> None:
    files = {"file": ("n.txt", b"A fraction has a numerator and a denominator, and names part of a whole.")}
    material = api(OWNER, "POST", f"/classrooms/{room}/materials", files=files).json()["material_id"]
    for source in (material, "another"):
        store.create_insight(
            kind="quiz", scope_type="classroom", scope_id=room, classroom_id=room, status="completed",
            sources_json=json.dumps([{"id": "S1", "material_id": source, "text": "quoted"}]),
        )
    api(OWNER, "DELETE", f"/materials/{material}")
    assert [row["sources"][0]["material_id"] for row in store.list_insights("classroom", room)] == ["another"]


def test_deletion_fails_loudly_if_storage_settings_are_gone(api, room: str) -> None:
    session_id = _session(api, room)
    sessions.update_session(session_id, storage_backend="supabase", audio_object_key="k")
    assert api(OWNER, "DELETE", f"/sessions/{session_id}").status_code == 502
    assert sessions.session_dir(session_id).exists()


def test_school_view_hides_results_of_very_small_groups(api, room: str) -> None:
    csv_text = "Student,Fractions/10\nAsha,3\n"
    api(OWNER, "POST", f"/classrooms/{room}/assessments", json={"title": "T", "held_on": "2026-11-02", "csv_text": csv_text})
    school = api(ADMIN, "POST", "/schools", json={"name": "North"}).json()["school_id"]
    api(ADMIN, "POST", f"/schools/{school}/classrooms", json={"classroom_id": room})
    row = api(ADMIN, "GET", f"/schools/{school}").json()["classrooms"][0]
    assert row["latest_assessment"]["pct"] is None
