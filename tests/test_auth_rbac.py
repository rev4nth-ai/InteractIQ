"""Authentication and classroom isolation. Live Supabase is not required."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from classroom_analytics.api.access import can_access_classroom, can_access_session
from classroom_analytics.api.app import app
from classroom_analytics.api.auth import auth_required


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("INTERACTIQ_DATA_DIR", str(tmp_path / "sessions"))
    monkeypatch.delenv("INTERACTIQ_DATABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "0")
    return TestClient(app)


def test_login_can_be_switched_off_for_local_use(client: TestClient) -> None:
    assert auth_required() is False
    assert client.get("/api/health").json()["auth_required"] is False
    created = client.post("/api/sessions", json={"title": "Open local"})
    assert created.status_code == 200


def test_unauthenticated_requests_are_rejected_when_auth_required(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "1")
    assert client.get("/api/sessions").status_code == 401
    assert client.get("/api/classrooms").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/health").status_code == 200


def test_invalid_token_is_unauthorized(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable-test-key")
    response = client.get("/api/sessions", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401


def _as_user(monkeypatch: pytest.MonkeyPatch, user: dict) -> None:
    monkeypatch.setenv("INTERACTIQ_REQUIRE_AUTH", "1")

    def fake_auth(authorization: str | None) -> dict:
        if not authorization:
            from classroom_analytics.api.auth import AuthError

            raise AuthError(401, "Authentication required.")
        return user

    monkeypatch.setattr("classroom_analytics.api.app.authenticate_header", fake_auth)


def test_teacher_cannot_read_another_teachers_session(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    teacher_a = {"user_id": "teacher-a", "email": "a@example.com", "role": "teacher", "auth_disabled": False}
    teacher_b = {"user_id": "teacher-b", "email": "b@example.com", "role": "teacher", "auth_disabled": False}
    _as_user(monkeypatch, teacher_a)
    created = client.post("/api/sessions", json={"title": "A class", "consent_recording": True}, headers={"Authorization": "Bearer a"})
    assert created.status_code == 200
    session_id = created.json()["session_id"]
    assert created.json()["owner_user_id"] == "teacher-a"
    _as_user(monkeypatch, teacher_b)
    denied = client.get(f"/api/sessions/{session_id}", headers={"Authorization": "Bearer b"})
    assert denied.status_code == 403
    listed = client.get("/api/sessions", headers={"Authorization": "Bearer b"}).json()["sessions"]
    assert all(row["session_id"] != session_id for row in listed)


def test_student_cannot_open_private_session(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    teacher = {"user_id": "teacher-a", "email": "a@example.com", "role": "teacher", "auth_disabled": False}
    student = {"user_id": "student-a", "email": "s@example.com", "role": "student", "auth_disabled": False}
    _as_user(monkeypatch, teacher)
    session_id = client.post(
        "/api/sessions",
        json={"title": "Private", "consent_recording": True},
        headers={"Authorization": "Bearer a"},
    ).json()["session_id"]
    _as_user(monkeypatch, student)
    assert client.get(f"/api/sessions/{session_id}", headers={"Authorization": "Bearer s"}).status_code == 403
    assert client.post("/api/classrooms", json={"name": "Nope"}, headers={"Authorization": "Bearer s"}).status_code == 403


def test_admin_can_open_legacy_unowned_session(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    session_id = client.post("/api/sessions", json={"title": "Legacy"}).json()["session_id"]
    admin = {"user_id": "admin-1", "email": "admin@example.com", "role": "admin", "auth_disabled": False}
    _as_user(monkeypatch, admin)
    assert client.get(f"/api/sessions/{session_id}", headers={"Authorization": "Bearer admin"}).status_code == 200


def test_access_helpers_respect_roles() -> None:
    classroom = {"classroom_id": "c1", "owner_user_id": "teacher-a", "members": [{"user_id": "teacher-a", "role": "teacher"}]}
    session = {"session_id": "s1", "owner_user_id": "teacher-a", "classroom_id": "c1"}
    teacher_b = {"user_id": "teacher-b", "role": "teacher"}
    student = {"user_id": "student-a", "role": "student"}
    assert can_access_classroom(classroom, teacher_b) is False
    assert can_access_session(session, teacher_b) is False
    assert can_access_session(session, student) is False
    assert can_access_session({"session_id": "legacy"}, {"user_id": "admin-1", "role": "admin"}) is True
